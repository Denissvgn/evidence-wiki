"""What only the basis source can say about a stem's vectors.

A vector file records behaviour; these checks tie it to the source that behaved:

* guard sites -- a refusal's guard is one whole expression or one whole simple statement
  of the basis source, named by a verbatim fragment that occurs once (or by the fragment
  and which occurrence is meant);
* guard removal -- in an instrumented copy of the basis stem each guard must run while
  its vector is refused, lie on the path the exception took, and turn the vector red
  when it is removed; a line off that path is a declared setup line, checked for the
  same effect. Removing a guard runs whatever code lies beyond it, so a vector whose
  path leads on to code declared effectful is never run with its guard removed;
* executed lines -- every statement line inside the stem's functions is executed by some
  vector run on a freshly loaded stem, and every lambda and one-line function is called,
  or the cases file declares it unreached, so a thin vector set cannot pass as a
  complete one;
* own source -- the basis stem defines what the vectors cover and imports only the
  standard library, its sibling scripts and the project's declared dependencies.

Nothing here runs git, and nothing writes outside a temporary directory.
"""

from __future__ import annotations

import ast
import bisect
import builtins
import dataclasses
import importlib.metadata
import re
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

from tests import _conformance as conformance

#: The name an instrumented stem copy reaches its probe by.
PROBE = "__conformance_guard__"
#: How many unexecuted lines a refusal lists before it only counts them.
LISTED_LINES = 25
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.Module)


class BasisProblem(ValueError):
    """A fragment does not name what it should in the basis source."""


@dataclasses.dataclass(frozen=True)
class Site:
    """One guard in the basis source: a whole expression or a whole simple statement."""

    kind: str  # "expression" or "statement"
    start: int
    end: int
    line: int
    text: str

    def __str__(self) -> str:
        return f"line {self.line} {self.text!r}"


def _header_end(node: ast.stmt) -> int:
    """The last line of a statement's own code: all of a simple one, the header of a compound one."""
    body = getattr(node, "body", None)
    if not body:
        return node.end_lineno
    first = body[0]
    start = min([first.lineno, *(item.lineno for item in getattr(first, "decorator_list", []))])
    return max(node.lineno, start - 1)


class SourceIndex:
    """A stem's source with its syntax tree, addressable by character offset."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.tree = ast.parse(source)
        self.lines = source.split("\n")
        self._starts = [0]
        for line in self.lines[:-1]:
            self._starts.append(self._starts[-1] + len(line) + 1)
        # A statement wins over the expression that is its whole text (``f(x)`` on a line).
        self._nodes: dict[tuple[int, int], ast.AST] = {}
        self._parents: dict[ast.AST, ast.AST] = {}
        self.statements: list[ast.stmt] = []
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self._parents[child] = node
            if isinstance(node, ast.stmt):
                self.statements.append(node)
            if isinstance(node, (ast.stmt, ast.expr)) and hasattr(node, "end_lineno"):
                span = self.span(node)
                if isinstance(node, ast.stmt) or span not in self._nodes:
                    self._nodes[span] = node

    def offset(self, line: int, column: int) -> int:
        """A character offset from a line number and the UTF-8 byte column ``ast`` reports."""
        return self._starts[line - 1] + len(self.lines[line - 1].encode("utf-8")[:column].decode("utf-8"))

    def span(self, node: ast.AST) -> tuple[int, int]:
        return self.offset(node.lineno, node.col_offset), self.offset(node.end_lineno, node.end_col_offset)

    def line_of(self, offset: int) -> int:
        return bisect.bisect_right(self._starts, offset)

    def find(self, text: str, occurrence: int | None) -> int:
        """Where the one occurrence of ``text`` that is meant starts."""
        found, at = [], self.source.find(text)
        while at >= 0:
            found.append(at)
            at = self.source.find(text, at + 1)
        lines = [self.line_of(item) for item in found]
        if not found:
            raise BasisProblem(f"{text!r} is not verbatim in the basis source")
        if occurrence is None and len(found) > 1:
            raise BasisProblem(f"{text!r} occurs {len(found)} times (lines {lines}); name one as ({text!r}, n) "
                               "or quote a fragment that occurs once")
        if occurrence is not None and len(found) == 1:
            raise BasisProblem(f"{text!r} occurs once; write it without an occurrence number")
        if occurrence is not None and occurrence > len(found):
            raise BasisProblem(f"{text!r} occurs {len(found)} times (lines {lines}), not {occurrence}")
        return found[(occurrence or 1) - 1]

    def site(self, text: str, occurrence: int | None) -> Site:
        """The guard ``text`` names, or the reason it names none."""
        start = self.find(text, occurrence)
        end, line = start + len(text), self.line_of(start)
        node = self._nodes.get((start, end))
        if node is None:
            around = min(((low, high) for low, high in self._nodes if low <= start and end <= high),
                         key=lambda span: span[1] - span[0], default=None)
            inside = max(((low, high) for low, high in self._nodes if start <= low and high <= end),
                         key=lambda span: span[1] - span[0], default=None)
            hints = [f"{label} {self.source[span[0]:span[1]][:200]!r}"
                     for label, span in (("the largest one inside it is", inside),
                                         ("the smallest one around it is", around)) if span is not None]
            raise BasisProblem(f"{text!r} (line {line}) is not one whole expression or one whole statement; "
                               + "; ".join(hints))
        if any(isinstance(item, (ast.Yield, ast.YieldFrom, ast.Await)) for item in ast.walk(node)):
            raise BasisProblem(f"{text!r} (line {line}) contains a yield or an await; removing it would change how "
                               "the function is driven, so name a condition or statement that has neither")
        if isinstance(node, ast.stmt):
            if hasattr(node, "body"):
                raise BasisProblem(f"{text!r} (line {line}) is a compound statement; name its condition or a "
                                   "statement inside it")
            before = self.source[self._starts[line - 1]:start]
            after = self.source[end:].split("\n", 1)[0].strip()
            if before.strip() or (after and not after.startswith("#")):
                raise BasisProblem(f"{text!r} (line {line}) shares its line with other code; name an expression")
            return Site("statement", start, end, line, text)
        if isinstance(node, ast.Starred) or isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)):
            raise BasisProblem(f"{text!r} (line {line}) is an assignment target, not a value")
        return Site("expression", start, end, line, text)

    def bound_names(self, site: Site) -> set[str]:
        """The names a statement site binds: those left unbound when it is skipped."""
        node = self._nodes[site.start, site.end]
        stored = {item.id for item in ast.walk(node) if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)}
        return stored | {(alias.asname or alias.name).split(".")[0] for item in ast.walk(node)
                         if isinstance(item, (ast.Import, ast.ImportFrom)) for alias in item.names}

    def uses(self, definition: ast.AST) -> list[tuple[int, list[str]]]:
        """Where the source uses what ``definition`` defines, outside it: the line, and the scopes around it.

        A method is found by attribute name, anything else by its bare name. Annotations
        do not count: nothing runs them.
        """
        method = isinstance(self._parents.get(definition), ast.ClassDef)
        found = []
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Attribute) and node.attr == definition.name if method
                    else isinstance(node, ast.Name) and node.id == definition.name
                    and isinstance(node.ctx, ast.Load)):
                continue
            scopes, child, parent, counts = [], node, self._parents.get(node), True
            while parent is not None:
                if child is getattr(parent, "annotation", None) or child is getattr(parent, "returns", None):
                    counts = False
                if parent is definition:
                    counts = False
                if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    scopes.append(parent.name)
                child, parent = parent, self._parents.get(parent)
            if counts:
                found.append((node.lineno, scopes))
        return sorted(found)

    def on_path(self, site: Site, lines: list[int]) -> bool:
        """Does ``site`` lie where an exception with these traceback lines came from?

        That is: inside the own code of a statement a traceback line belongs to (all of
        a simple statement, the header of a compound one), or inside the test of an
        ``if`` or ``while``, or the subject or guard of a ``match``, around one.
        """
        regions = []
        for line in set(lines):
            holding = [node for node in self.statements if node.lineno <= line <= _header_end(node)]
            if not holding:
                continue
            statement = min(holding, key=lambda node: (_header_end(node) - node.lineno, -node.col_offset))
            start = self.span(statement)[0]
            last = _header_end(statement)
            regions.append((start, self._starts[last] - 1 if last < len(self._starts) else len(self.source)))
            node = self._parents.get(statement)
            while node is not None and not isinstance(node, SCOPES):
                tests = ([node.test] if isinstance(node, (ast.If, ast.While))
                         else [node.subject] if isinstance(node, ast.Match)
                         else [node.guard] if isinstance(node, ast.match_case) and node.guard is not None else [])
                regions += [self.span(test) for test in tests]
                node = self._parents.get(node)
        return any(low <= site.start and site.end <= high for low, high in regions)

    def functions_through(self, lines: list[int]) -> list[tuple[int, int]]:
        """The line ranges of the functions an exception with these traceback lines passed through."""
        ranges = set()
        for line in set(lines):
            holding = [node for node in self.statements if node.lineno <= line <= _header_end(node)]
            node = min(holding, key=lambda item: (_header_end(item) - item.lineno, -item.col_offset), default=None)
            while node is not None and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                node = self._parents.get(node)
            if node is not None:
                ranges.add((node.lineno, node.end_lineno))
        return sorted(ranges)


# --------------------------------------------------------------------------- guard sites

def guard_sites(document: dict, source: str) -> tuple[dict[tuple[str, int | None], Site], list[str]]:
    """Every distinct guard and setup line of ``document`` located in ``source``, and those that are not there."""
    index, sites, problems = SourceIndex(source), {}, []
    for vector in document["vectors"]:
        for what, entries in (("guard", vector["guards"]), ("backstop", vector.get("backstops", [])),
                              ("setup", vector["setup"])):
            for text, occurrence, *_ in entries:
                if (text, occurrence) in sites:
                    continue
                try:
                    sites[text, occurrence] = index.site(text, occurrence)
                except BasisProblem as problem:
                    sites[text, occurrence] = None
                    problems.append(f"{vector['id']}: {what} {problem}")
    return {key: site for key, site in sites.items() if site is not None}, problems


def guard_site_problems(document: dict, source: str) -> list[str]:
    return guard_sites(document, source)[1]


# --------------------------------------------------------------------------- guard removal

def instrument(source: str, sites: list[Site]) -> str:
    """``source`` with site ``n`` routed through probe number ``n``.

    No line is added or moved and no scope is opened, so an assignment expression, a
    comprehension variable and a zero-argument ``super()`` keep working inside a site.
    """
    inserts = []
    for number, site in enumerate(sites):
        if site.kind == "statement":
            inserts.append((site.start, 1, -site.end, f"if {PROBE}.run({number}): "))
        else:
            inserts.append((site.start, 1, -site.end, f"({PROBE}.took({number}, ("))
            inserts.append((site.end, 0, -site.start, f")) if {PROBE}.keep({number}) else {PROBE}.constant({number}))"))
    pieces, at = [], 0
    # At one offset: closings before openings, inner closings first, outer openings first.
    for position, _, _, text in sorted(inserts):
        pieces += [source[at:position], text]
        at = position
    return "".join(pieces) + source[at:]


class GuardProbe:
    """What an instrumented stem copy calls at each site.

    A site that is not removed runs as written and its last run is recorded: a statement
    as reached (``True``), an expression with the truth of its value, or ``None`` when it
    started and raised. A removed statement is skipped; a removed expression is not
    evaluated and yields the constant it was replaced by.
    """

    def __init__(self) -> None:
        self.removed: dict[int, Any] = {}
        self.seen: dict[int, bool | None] = {}

    def start(self, removed: dict[int, Any]) -> None:
        self.removed, self.seen = dict(removed), {}

    def run(self, number: int) -> bool:
        if number in self.removed:
            return False
        self.seen[number] = True
        return True

    def keep(self, number: int) -> bool:
        if number in self.removed:
            return False
        self.seen[number] = None
        return True

    def took(self, number: int, value: Any) -> Any:
        try:
            self.seen[number] = bool(value)
        except Exception:  # a value with no truth of its own counts as one that passed
            self.seen[number] = True
        return value

    def constant(self, number: int) -> Any:
        return self.removed[number]


class _Opaque:
    """What a raising guard is replaced by when ``True`` or ``False`` may be the vector's own input."""

    def __repr__(self) -> str:
        return "<an object of no known type>"


class _OnlyUnbound(Exception):
    """A removal turned the vector red through nothing but a name the skipped statement binds."""


def _unbound(error: BaseException | None, names: set[str]) -> str | None:
    """The one of ``names`` that ``error``, or an exception it replaced, reports as not bound."""
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, NameError):
            # An unbound local carries its name in the message alone.
            quoted = re.search(r"'([^']+)'", str(error))
            name = error.name or (quoted.group(1) if quoted else None)
            if name in names:
                return name
        error = error.__cause__ or error.__context__
    return None


def _vector_removal_problems(module: ModuleType, probe: GuardProbe, index: SourceIndex, vector: dict,
                             guards: list[tuple[int, Site]], backstops: list[tuple[int, Site]],
                             setup: list[tuple[int, Site]], effectful: set[int]) -> list[str]:
    """Check one refusal vector's guards, backstops and setup lines.

    The unchanged vector runs first, and that run alone decides where the refusal comes
    from. Only then, and only when no function on that path goes on to code declared
    effectful, is anything removed.
    """
    binds = {number: (site, index.bound_names(site)) for number, site in [*guards, *backstops]
             if site.kind == "statement"}
    latest: dict = {}

    def now_at() -> str:
        """Where in the stem the latest run raised, as a clause for a message."""
        lines = conformance.stem_lines(latest.get("error"), module, chained=False)
        return f", now at line {lines[-1]} {index.lines[lines[-1] - 1].strip()[:80]!r}" if lines else ""

    def run(removed: dict[int, Any]) -> tuple[list[str], list[int]]:
        probe.start(removed)
        trace: dict = {}
        try:
            found = conformance.differences(vector["expect"], conformance.run_vector(module, vector, trace))
        except Exception as error:  # the harness itself could not run or encode the outcome
            found = [f"{type(error).__name__}: {error}"]
        latest.clear()
        latest.update(trace)
        for site, names in [binds[number] for number in removed if number in binds] if found else []:
            unbound = _unbound(trace.get("error"), names)
            if unbound is not None:
                raise _OnlyUnbound(
                    f"{vector['id']}: with the statement at {site} skipped the vector turns red only because "
                    f"{unbound!r}, which that statement binds, is then not bound "
                    f"({type(trace['error']).__name__}). Skipping any assignment does that, so it shows nothing "
                    "about the refusal. Name the expression that refuses instead -- the call or condition inside "
                    "the statement -- which is replaced by a value and not skipped. If the code after it reads or "
                    "changes anything outside the arguments, declare that code effectful and give the vector "
                    "beyond=: the guard is then attributed by the traceback of the unchanged call alone")
        return found, trace.get("lines", [])

    try:
        return _removal_problems(index, probe, vector, guards, backstops, setup, effectful, run, now_at)
    except _OnlyUnbound as problem:
        return [str(problem)]


def _removal_problems(index: SourceIndex, probe: GuardProbe, vector: dict, guards: list[tuple[int, Site]],
                      backstops: list[tuple[int, Site]], setup: list[tuple[int, Site]], effectful: set[int],
                      run: Callable[[dict[int, Any]], tuple[list[str], list[int]]],
                      now_at: Callable[[], str]) -> list[str]:
    name, beyond = vector["id"], vector.get("beyond")
    found, lines = run({})
    seen = dict(probe.seen)
    if found:
        return [f"{name}: the instrumented basis does not reproduce the stored outcome ({found[0]})"]
    for number, site in guards:
        if number not in seen:
            return [f"{name}: guard at {site} is not executed while the vector is refused. A check that would only "
                    "refuse once the guard is gone is a backstop=, not a guard"]
        if not index.on_path(site, lines):
            return [f"{name}: guard at {site} runs, but the refusal does not come through it: it is neither "
                    f"in a statement of the traceback (lines {sorted(set(lines))}) nor the test of an if or while "
                    "around one. Name the condition or statement the refusal comes out of; a line that only "
                    "prepares it is declared with setup="]
    for number, site in setup:
        if seen.get(number) is None:
            return [f"{name}: setup at {site} " + ("raises" if number in seen else "is not executed")
                    + " while the vector is refused; a setup line runs to completion before the refusal"]
        if index.on_path(site, lines):
            return [f"{name}: setup at {site} is where the refusal comes from; declare it as a guard"]
    risky = sorted(line for low, high in index.functions_through(lines) for line in effectful if low <= line <= high)
    if beyond is not None:
        return [] if risky else [f"{name}: beyond= says the code after the guard is effectful, but no function the "
                                 "refusal passes through has a line declared unreached as effectful; declare that "
                                 "line, or drop beyond= and let the guard be removed"]
    if risky:
        return [f"{name}: its guard is not removed, because the refusal passes through a function with a line "
                f"declared unreached as effectful (line {risky[0]}), and removing the guard might run it. Whether "
                "that line comes after the guard is not worked out: any such line in a function on the refusal's "
                "path rules removal out, also when the guard is the later of the two. Say so on the vector with "
                'beyond="effectful: <what that code reads or changes>"; the guard is then attributed by the '
                "traceback alone"]

    def gone(value: bool | None) -> Any:
        """What a removed site yields: the truth it did not have, or an object nothing knows where it raised."""
        return _Opaque() if value is None else not value

    raising = [site for number, site in guards if seen[number] is None]
    if raising and len(guards) == 1 and not backstops:
        # It raised, so no value is its opposite: any constant removes it, and none may leave the vector green.
        green = [constant for constant in (True, False) if not run({guards[0][0]: constant})[0]]
        # The constant may be the very value this input has further on (a call replaced by True that goes on
        # to fail on True as the input did). An object nothing knows cannot be: it settles which it is.
        if green and not run({guards[0][0]: _Opaque()})[0]:
            return [f"{name}: still refused identically with the raising guard at {raising[0]} replaced by "
                    f"{green[0]} and by an object of no known type: another check refuses this input the same "
                    f"way{now_at()}. Choose an input that only the guard refuses, or declare that check as a "
                    "backstop="]
    else:
        # A removed condition takes the value it did not have, a removed statement is skipped, and an
        # expression that raised is replaced by an object nothing knows.
        removed = {number: gone(seen[number]) for number, _ in guards}
        if len(guards) > 1 and not backstops:
            for number, site in guards:
                if not run({number: removed[number]})[0]:
                    return [f"{name}: guard at {site} does not decide this refusal: the vector is still refused "
                            "identically when it alone is removed"]
        for position, (number, site) in enumerate(backstops):
            found, path = run(removed)
            if found:
                return [f"{name}: already red with its guard" + (f" and first {position} backstop(s)" if position
                                                                 else "") + f" removed; the backstop at {site} "
                        "refuses nothing here, so do not declare it"]
            if number not in probe.seen or not index.on_path(site, path):
                return [f"{name}: backstop at {site} does not run or is off the path of the refusal once what "
                        "comes before it is removed; a backstop is the check that then refuses the input "
                        "identically"]
            removed[number] = gone(probe.seen[number])
        if not run(removed)[0]:
            return [f"{name}: still refused identically with its guard" + ("s and backstops" if backstops else "(s)")
                    + f" removed ({'; '.join(str(site) for _, site in [*guards, *backstops])}): another check "
                    f"refuses this input the same way{now_at()}. Choose an input that only the guard refuses, or "
                    "declare that check as a backstop="]
        for number, site in backstops:
            if run({key: item for key, item in removed.items() if key != number})[0]:
                return [f"{name}: backstop at {site} does not refuse this input on its own (the vector is red when "
                        "everything else is removed and it is left in place)"]
    for number, site in setup:
        if not run({number: not seen[number]})[0]:
            return [f"{name}: still refused identically without the setup at {site}; the refusal does not depend "
                    "on it, so do not declare it"]
    return []


def guard_removal_problems(document: dict, scripts: Path, *, after: str | None = None,
                           progress: Callable[[dict], None] | None = None) -> list[str]:
    """Check every refusal vector's guards, backstops and setup lines against an instrumented copy of ``scripts``.

    This runs stem code with guards removed, in this process. The capture tool calls it
    in a child process with a time limit and a throwaway working directory. ``after``
    resumes behind the vector with that id; ``progress`` is told which vector starts
    and what each one's problems are.
    """
    stem = document["stem"]
    source = (scripts / f"{stem}.py").read_text(encoding="utf-8")
    sites, problems = guard_sites(document, source)
    if problems:
        return problems
    numbers = {key: number for number, key in enumerate(sites)}
    probe, missing, index = GuardProbe(), object(), SourceIndex(source)
    effectful = {line for entry in document.get("coverage", {}).get("unreached", [])
                 if entry["reason"].startswith("effectful: ") for line in entry["lines"]}
    report = progress or (lambda event: None)
    previous = getattr(builtins, PROBE, missing)
    with tempfile.TemporaryDirectory(prefix="conformance-guards-") as scratch:
        copy = Path(scratch) / "scripts"
        shutil.copytree(scripts, copy, ignore=shutil.ignore_patterns("__pycache__"))
        (copy / f"{stem}.py").write_text(instrument(source, list(sites.values())), encoding="utf-8")
        # Through builtins, so the stem finds the probe wherever a guard runs, import time included.
        setattr(builtins, PROBE, probe)
        try:
            try:
                module = conformance.ScriptTree("guard-removal", copy).load(stem)
            except (Exception, SystemExit) as error:
                return [f"{stem}: the instrumented copy does not load ({type(error).__name__}: {error}); a guard "
                        "names source that cannot be wrapped in a call"]
            waiting = after is not None
            for vector in document["vectors"]:
                if waiting or not vector["guards"] or not conformance.runnable(vector):
                    waiting = waiting and vector["id"] != after
                    continue
                report({"vector": vector["id"]})
                numbered = [[(numbers[text, occurrence], sites[text, occurrence])
                             for text, occurrence, *_ in entries]
                            for entries in (vector["guards"], vector.get("backstops", []), vector["setup"])]
                found = _vector_removal_problems(module, probe, index, vector, *numbered, effectful)
                report({"problems": found})
                problems += found
        finally:
            if previous is missing:
                delattr(builtins, PROBE)
            else:
                setattr(builtins, PROBE, previous)
            sys.modules.pop(f"conformance_guard-removal_{stem}", None)
    return problems


# --------------------------------------------------------------------------- executed lines

def _unexecuted_ranges(index: SourceIndex, excluded: dict[str, str]) -> list[tuple[int, int]]:
    """The line ranges of names excluded in a way that leaves their bodies unexecuted."""
    wanted = {name for name, reason in excluded.items()
              if reason.partition(": ")[0] in conformance.UNEXECUTED_EXCLUSIONS}
    ranges = []
    for node in conformance._public_statements(index.tree.body):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if node.name in wanted:
            ranges.append((node.lineno, node.end_lineno))
        for item in getattr(node, "body", []) if isinstance(node, ast.ClassDef) else []:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and f"{node.name}.{item.name}" in wanted:
                ranges.append((item.lineno, item.end_lineno))
    return ranges


def statement_lines(index: SourceIndex, excluded: dict[str, str]) -> dict[int, ast.stmt]:
    """Every statement inside a function body, by its first line, outside unexecuted exclusions.

    Left out: docstrings and other bare constants, ``global``/``nonlocal`` and bare
    annotations, which compile to nothing a line can be seen running.
    """
    outside = _unexecuted_ranges(index, excluded)
    statements: dict[int, ast.stmt] = {}
    for function in ast.walk(index.tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if any(low <= function.lineno <= high for low, high in outside):
            continue
        for node in ast.walk(function):
            if node is function or not isinstance(node, ast.stmt):
                continue
            if isinstance(node, (ast.Global, ast.Nonlocal)) or (isinstance(node, ast.Expr)
                                                                   and isinstance(node.value, ast.Constant)):
                continue
            if isinstance(node, ast.AnnAssign) and node.value is None:
                continue
            current = statements.get(node.lineno)
            if current is None or node.end_lineno > current.end_lineno:
                statements[node.lineno] = node
    return statements


def called_lines(index: SourceIndex, excluded: dict[str, str]) -> dict[int, tuple[int, str]]:
    """Lines whose code runs only when something defined on them is called, with what must be called.

    A lambda, and a function whose body starts on its ``def`` line: the line itself runs
    when the definition does, so only a call shows that the body ran. The value is the
    ``(first line, name)`` a call of that code reports.
    """
    outside = _unexecuted_ranges(index, excluded)
    found: dict[int, tuple[int, str]] = {}
    for node in ast.walk(index.tree):
        if isinstance(node, ast.Lambda):
            key = (node.lineno, "<lambda>")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body[0].lineno == node.lineno:
            key = (min([node.lineno, *(item.lineno for item in node.decorator_list)]), node.name)
        else:
            continue
        if not any(low <= node.lineno <= high for low, high in outside):
            found[node.lineno] = key
    return found


def _free_tool() -> int:
    """A ``sys.monitoring`` tool id nobody holds, the two without a reserved purpose first."""
    for number in (4, 3, 5, 2, 1, 0):
        if sys.monitoring.get_tool(number) is None:
            return number
    raise RuntimeError("every sys.monitoring tool id is taken, so executed lines cannot be recorded")


def executed(module: ModuleType, vectors: list[dict]) -> tuple[set[int], set[tuple[int, str]]]:
    """The lines of ``module``'s own file that running ``vectors`` executes, and the code it calls there.

    Recorded through ``sys.monitoring``, which sees every thread. A trace function
    would not do: it belongs to one thread, and the first ``RecursionError`` raised
    while the interpreter calls it switches it off for good, after which every line of
    every later vector looks unexecuted. A monitoring callback that cannot be called
    at the recursion limit raises in the monitored code instead and stays registered,
    so the record does not depend on the order of the vectors.
    """
    path, lines, calls = module.__file__, set(), set()
    monitoring = sys.monitoring
    wanted = monitoring.events.LINE | monitoring.events.PY_START

    def on_line(code: Any, line: int) -> Any:
        if code.co_filename == path:
            lines.add(line)
        return monitoring.DISABLE  # one sighting of a line is all that is asked

    def on_start(code: Any, offset: int) -> Any:
        if code.co_filename == path:
            calls.add((code.co_firstlineno, code.co_name))
        return monitoring.DISABLE

    tool = _free_tool()
    monitoring.use_tool_id(tool, "conformance-executed-lines")
    try:
        monitoring.register_callback(tool, monitoring.events.LINE, on_line)
        monitoring.register_callback(tool, monitoring.events.PY_START, on_start)
        monitoring.set_events(tool, wanted)
        monitoring.restart_events()  # what an earlier recording has already seen counts again
        for vector in vectors:
            try:
                conformance.run_vector(module, vector)
            except (conformance.Unencodable, conformance.StubRefused):
                pass  # the lines still ran; what cannot be recorded is reported where outcomes are compared
            if monitoring.get_tool(tool) != "conformance-executed-lines" or monitoring.get_events(tool) != wanted:
                raise RuntimeError(f"{vector['id']}: the recording of executed lines was switched off while it ran")
    finally:
        monitoring.set_events(tool, 0)
        monitoring.register_callback(tool, monitoring.events.LINE, None)
        monitoring.register_callback(tool, monitoring.events.PY_START, None)
        monitoring.free_tool_id(tool)
    return lines, calls


def coverage_record(document_vectors: list[dict], excluded: dict[str, str], unreached: list[tuple], source: str,
                    fresh: Callable[[], ModuleType], runnable: Callable[[dict], bool] | None = None,
                    optional: list[int] | None = None) -> tuple[dict, list[str]]:
    """The ``coverage`` header for these vectors, and what keeps it from being complete.

    ``fresh`` loads the stem anew. The vectors are traced in file order on that load and
    on no other, so a line that fills a module-level cache on first use is executed the
    same way wherever the record is made or checked.

    A vector may need a distribution (``needs``). Where every vector is run (``runnable``
    is None) the header names, as ``optional``, the lines that only those vectors execute:
    a second trace of the others tells. Where ``runnable`` leaves some out, ``optional``
    is the header's own list, those lines may stay unexecuted and are counted as executed,
    and the lines the vectors that do run execute are checked as they always are.
    """
    index = SourceIndex(source)
    statements, callables = statement_lines(index, excluded), called_lines(index, excluded)
    definitions = {node.lineno: node for node in ast.walk(index.tree)
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    skipped = [name for name, reason in excluded.items()
               if reason.partition(": ")[0] in conformance.UNEXECUTED_EXCLUSIONS]
    required = set(statements) | set(callables)

    def reached(vectors: list[dict]) -> tuple[set[int], set[int]]:
        """The lines these vectors execute on a fresh load, and the callables among them that are never called."""
        hit, calls = executed(fresh(), vectors)
        uncalled = {line for line, key in callables.items() if key not in calls}
        ran = {line for line, node in statements.items()
               if any(item in hit for item in range(line, _header_end(node) + 1))}
        return (ran | set(callables)) - uncalled, uncalled

    runs = document_vectors if runnable is None else [vector for vector in document_vectors if runnable(vector)]
    done, uncalled = reached(runs)
    needing = any(vector.get("needs") for vector in document_vectors)
    problems, declared, entries = [], set(), []
    if runnable is None:
        optional = sorted((done - reached([vector for vector in document_vectors if not vector.get("needs")])[0])
                          & required) if needing else []
    else:
        optional = sorted(optional or [])
        if optional and not any(vector.get("needs") for vector in runs) and set(optional) & done:
            problems.append(f"coverage.optional lists lines {sorted(set(optional) & done)} that the vectors without "
                            "needs execute; capture again")
        if not set(optional) <= required:
            problems.append(f"coverage.optional lists lines {sorted(set(optional) - required)} that are not "
                            "statement lines the vectors must execute; capture again")
    spans, whole = _unexecuted_ranges(index, excluded), []
    for text, occurrence, reason in unreached:
        try:
            line = index.line_of(index.find(text, occurrence))
        except BasisProblem as problem:
            problems.append(f"unreached {problem}")
            continue
        if line not in required and line not in definitions:
            problems.append(f"unreached {text!r} (line {line}) does not start a statement inside a function the "
                            "vectors must execute, nor a def or class")
            continue
        if reason.startswith("excluded: ") and line in definitions:
            whole.append((text, reason, definitions[line]))  # checked below, once every declaration is known
        elif reason.startswith("excluded: ") and not any(re.search(rf"\b{re.escape(name)}\b", reason)
                                                         for name in skipped):
            problems.append(f"unreached {text!r}: an 'excluded:' reason names the excluded callers, and none of "
                            f"{sorted(skipped)} is named")
            continue
        # A def or class line stands for the whole definition; any other line for the statement it starts.
        last = (definitions[line].end_lineno if line in definitions
                else statements[line].end_lineno if line in statements else line)
        lines = sorted(item for item in required if line <= item <= last)
        if not lines:
            problems.append(f"unreached {text!r} (line {line}) holds no statement line the vectors must execute")
            continue
        running = [item for item in lines if item in done]
        if running or declared & set(lines):
            problems.append(f"unreached {text!r} (lines {lines[0]}-{lines[-1]}): "
                            + (f"lines {running} are executed by the vectors" if running else "declared twice")
                            + "; declare only statements no vector runs")
            continue
        declared |= set(lines)
        spans.append((line, last))
        entries.append({"text": text, "occurrence": occurrence, "reason": reason, "lines": lines})
    for text, reason, definition in whole:
        # A definition is out of the vectors' reach when every use of it is: in an excluded name, or declared.
        uses = index.uses(definition)
        open_uses = [line for line, _ in uses if not any(low <= line <= high for low, high in spans)]
        users = sorted({name for _, scopes in uses for name in scopes})
        if open_uses:
            shown = "; ".join(f"line {line}: {index.lines[line - 1].strip()[:80]}" for line in open_uses[:5])
            problems.append(f"unreached {text!r}: {definition.name} is used where the vectors may run it ({shown}). "
                            "'excluded:' is for a definition whose every use lies inside an excluded name or in "
                            "lines declared unreached; declare those lines with their own reason, or cover "
                            f"{definition.name} through its caller")
        elif not uses:
            problems.append(f"unreached {text!r}: nothing in the stem uses {definition.name}; a definition nothing "
                            "calls is declared 'unreachable:'")
        elif not any(re.search(rf"\b{re.escape(name)}\b", reason) for name in users):
            problems.append(f"unreached {text!r}: an 'excluded:' reason names a function that uses "
                            f"{definition.name}, and none of {users} is named")
    missed = sorted(required - done - declared - set(optional))
    if missed:
        shown = [f"line {line}: {index.lines[line - 1].strip()[:100]}"
                 + (f" ({callables[line][1]} is defined but never called)" if line in uncalled else "")
                 for line in missed[:LISTED_LINES]]
        more = f"; and {len(missed) - LISTED_LINES} more" if len(missed) > LISTED_LINES else ""
        problems.append(f"{len(missed)} of {len(required)} statement lines are executed by no vector; add vectors "
                        f"that run them (a line no input can reach is declared with CASES.unreached): "
                        + "; ".join(shown) + more)
    record = {"statements": len(required), "executed": len((done | set(optional)) & required), "unreached": entries}
    return {**record, **({"optional": optional} if optional else {})}, problems


def coverage_problems(document: dict, source: str, fresh: Callable[[], ModuleType],
                      runnable: Callable[[dict], bool] | None = None) -> list[str]:
    """Does the stored ``coverage`` header describe these vectors run against a fresh load of ``source``?

    With ``runnable``, vectors it rejects are not run (a distribution they need is not installed):
    the lines only they execute are the header's ``optional`` ones, taken on trust here and checked
    wherever every vector runs.
    """
    unreached = [(entry["text"], entry["occurrence"], entry["reason"]) for entry in document["coverage"]["unreached"]]
    everything = runnable is None or all(map(runnable, document["vectors"]))
    record, problems = coverage_record(document["vectors"], document["surface"]["excluded"], unreached, source,
                                       fresh, None if everything else runnable,
                                       document["coverage"].get("optional"))
    if not problems and conformance.canonical(record) != conformance.canonical(document["coverage"]):
        problems.append(f"coverage header {conformance.canonical(document['coverage'])[:200]} is not what the "
                        f"vectors execute: {conformance.canonical(record)[:200]}")
    return problems


# --------------------------------------------------------------------------- own source

OWN_SOURCE_RULE = ("vectors are captured only from a commit where the stem defines these names itself. Use the last "
                   "commit on the default branch before they moved; after that the stem's vectors change only "
                   "through the ledger")


def _distribution(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def project_modules(pyproject: Path) -> tuple[dict[str, str], set[str]]:
    """Importable top-level modules of the project's installed dependencies, and of the project itself.

    The first maps each module to the distribution that ``[project]`` in ``pyproject``
    declares (``dependencies`` and every optional group) and that is installed here.
    """
    try:
        project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {})
    except (OSError, tomllib.TOMLDecodeError):
        return {}, set()
    requirements = [*project.get("dependencies", []),
                    *(item for group in project.get("optional-dependencies", {}).values() for item in group)]
    declared = {_distribution(re.match(r"[A-Za-z0-9._-]+", item.strip()).group(0)) for item in requirements}
    own = _distribution(project.get("name", ""))
    dependencies, itself = {}, set()
    for module, distributions in importlib.metadata.packages_distributions().items():
        for distribution in distributions:
            if _distribution(distribution) in declared:
                dependencies[module] = distribution
            elif _distribution(distribution) == own:
                itself.add(module)
    return dependencies, itself


def imported_modules(source: str) -> list[str]:
    """Every absolute module name the source imports, once, in order of first use."""
    names = []
    for node in ast.walk(ast.parse(source)):
        names += ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                  else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
    return list(dict.fromkeys(names))


def import_problems(stem: str, source: str, scripts: Path, pyproject: Path) -> list[str]:
    """Imports of the basis stem whose behaviour would not come from the basis or a declared dependency."""
    dependencies, itself = project_modules(pyproject)
    own: dict[str, list[str]] = {}
    foreign: dict[str, list[str]] = {}
    for name in imported_modules(source):
        top = name.split(".")[0]
        if top in sys.stdlib_module_names or (scripts / f"{top}.py").is_file() or top in dependencies:
            continue
        (own if top in itself else foreign).setdefault(top, []).append(name)
    return ([f"{stem}.py imports {', '.join(names)}: the project's own package. Capture reads only the scripts "
             f"directory at the basis, so what {top} does would come from this checkout and not from the basis; a "
             "stem that calls into it cannot be captured" for top, names in own.items()]
            + [f"{stem}.py imports {', '.join(names)}, which is neither the standard library, a sibling script nor "
               "an installed dependency that pyproject.toml declares" for names in foreign.values()])


def loaded_distributions(modules: set[str], pyproject: Path) -> tuple[list[list[str]], list[str]]:
    """What a replay of the vectors imported from outside the standard library and the scripts.

    ``modules`` are the top-level modules a clean process gained while it loaded the stem
    and ran every vector, siblings and their imports included. Returned are the
    distributions behind them with the versions installed here, and with what else is
    known to matter about their build -- declared dependencies
    and, when a sibling reaches into it, the project's own package -- and the modules
    of distributions that ``pyproject`` does not declare.
    """
    dependencies, itself = project_modules(pyproject)
    installed = importlib.metadata.packages_distributions()
    used = {dependencies[name] for name in modules if name in dependencies}
    used |= {distribution for name in modules if name in itself for distribution in installed.get(name, [])}
    undeclared = sorted(name for name in modules if name in installed and name not in dependencies
                        and name not in itself)
    return [conformance.dependency_entry(name) for name in sorted(used)], undeclared


def own_source_problems(document: dict, source: str) -> list[str]:
    """Listed names the basis stem does not define itself.

    A private name counts as defined like a public one: a helper written with ``def``
    in the stem can be a target. One the stem imports cannot, whatever its name.

    Also: private names that are excluded. An exclusion answers for a public name
    that has no vectors, and some leave a whole body out of the lines the vectors must
    execute. A private name owes no vectors, and its lines are not given up on its
    name alone: each one no vector runs is declared unreached.
    """
    surface, stem = document["surface"], document["stem"]
    defined = conformance.defined_names(source)
    # A name excluded as defined in a sibling is by its own account not defined here; that claim is checked
    # against the loaded stem, where the function list is.
    elsewhere = {name for name, reason in surface["excluded"].items() if reason.startswith("defined-in: ")}
    problems = [f"{name} is not defined in {stem}.py at the basis (it is imported or re-exported there)"
                for name in sorted((set(surface["covered"]) | set(surface["excluded"])) - elsewhere)
                if name not in defined]
    private = [f"{name} is private and cannot be excluded: only a public name is, and a private one needs no "
               "exclusion to go without vectors. Declare each of its lines that no vector runs with "
               "CASES.unreached, or cover it as a target"
               for name in sorted(surface["excluded"]) if any(part.startswith("_") for part in name.split("."))]
    return ([*problems, OWN_SOURCE_RULE] if problems else []) + private
