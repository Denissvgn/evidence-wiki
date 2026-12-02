"""What only the basis source can say about a stem's vectors.

A vector file records behaviour; these checks tie it to the source that behaved:

* guard sites -- a refusal's guard is one whole expression or one whole simple statement
  of the basis source, named by a verbatim fragment that occurs once (or by the fragment
  and which occurrence is meant);
* guard removal -- in an instrumented copy of the basis stem each refusal vector must
  be refused while its guards run and go red once they are removed;
* executed lines -- every statement line inside the stem's functions is executed by some
  vector or declared unreached, so a thin vector set cannot pass as a complete one;
* own source -- the basis stem defines what the vectors cover, from the standard library
  and its sibling scripts alone.

Nothing here runs git, and nothing writes outside a temporary directory.
"""

from __future__ import annotations

import ast
import bisect
import builtins
import dataclasses
import shutil
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

from tests import _conformance as conformance

#: The name an instrumented stem copy reaches its probe by.
PROBE = "__conformance_guard__"
#: How many unexecuted lines a refusal lists before it only counts them.
LISTED_LINES = 25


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
        for node in ast.walk(self.tree):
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


# --------------------------------------------------------------------------- guard sites

def guard_sites(document: dict, source: str) -> tuple[dict[tuple[str, int | None], Site], list[str]]:
    """Every distinct guard of ``document`` located in ``source``, and those that are not there."""
    index, sites, problems = SourceIndex(source), {}, []
    for vector in document["vectors"]:
        for text, occurrence in vector["guards"]:
            if (text, occurrence) in sites:
                continue
            try:
                sites[text, occurrence] = index.site(text, occurrence)
            except BasisProblem as problem:
                sites[text, occurrence] = None
                problems.append(f"{vector['id']}: guard {problem}")
    return {key: site for key, site in sites.items() if site is not None}, problems


def guard_site_problems(document: dict, source: str) -> list[str]:
    return guard_sites(document, source)[1]


# --------------------------------------------------------------------------- guard removal

def instrument(source: str, sites: list[Site]) -> str:
    """``source`` with site ``n`` routed through probe number ``n``. No line is added or moved."""
    inserts = []
    for number, site in enumerate(sites):
        if site.kind == "statement":
            inserts.append((site.start, 1, -site.end, f"if {PROBE}.reached({number}): "))
        else:
            inserts.append((site.start, 1, -site.end, f"{PROBE}.value({number}, lambda: ("))
            inserts.append((site.end, 0, -site.start, "))"))
    pieces, at = [], 0
    # At one offset: closings before openings, inner closings first, outer openings first.
    for position, _, _, text in sorted(inserts):
        pieces += [source[at:position], text]
        at = position
    return "".join(pieces) + source[at:]


class GuardProbe:
    """What an instrumented stem copy calls at each guard site.

    A site that is not removed runs as written and its last run is recorded: a statement
    as reached (``True``), an expression with the truth of its value, or ``None`` when it
    raised. A removed statement is skipped; a removed expression is not evaluated and
    yields the constant it was replaced by.
    """

    def __init__(self) -> None:
        self.removed: dict[int, Any] = {}
        self.seen: dict[int, bool | None] = {}

    def start(self, removed: dict[int, Any]) -> None:
        self.removed, self.seen = dict(removed), {}

    def reached(self, number: int) -> bool:
        if number in self.removed:
            return False
        self.seen[number] = True
        return True

    def value(self, number: int, compute: Any) -> Any:
        if number in self.removed:
            return self.removed[number]
        self.seen[number] = None
        result = compute()
        self.seen[number] = bool(result)
        return result


def _vector_removal_problems(module: ModuleType, probe: GuardProbe, vector: dict, numbered: list[tuple[int, Site]],
                             ) -> list[str]:
    """Peel the vector's guards off in order: refused the same way until the last one goes."""
    def differs(removed: dict[int, Any]) -> list[str]:
        probe.start(removed)
        try:
            return conformance.differences(vector["expect"], conformance.run_vector(module, vector))
        except Exception as error:  # the harness itself could not run or encode the outcome
            return [f"{type(error).__name__}: {error}"]

    name, removed = vector["id"], {}
    for position, (number, site) in enumerate(numbered):
        found = differs(removed)
        if found and position == 0:
            return [f"{name}: the instrumented basis does not reproduce the stored outcome ({found[0]})"]
        if found:
            return [f"{name}: already red once its first {position} guard(s) are removed; the guards after "
                    f"them refuse nothing here, so do not declare them ({site})"]
        if number not in probe.seen:
            return [f"{name}: guard at {site} is not executed while the vector is refused"
                    + (" (with the guards before it removed)" if position else "")]
        if probe.seen[number] is None:
            # It raised, so no value is its opposite: any constant removes it, and none may leave the vector green.
            if len(numbered) > 1:
                return [f"{name}: guard at {site} raises instead of taking a value; such a guard is declared "
                        "alone. In a list, name the statement it is in"]
            return [f"{name}: still refused identically with the raising guard at {site} replaced by {constant}: "
                    "another check refuses this input the same way. Choose an input that only the guard refuses, "
                    "or name the statements involved" for constant in (True, False) if not differs({number: constant})]
        # A removed condition takes the value it did not have; a removed statement is skipped.
        removed[number] = not probe.seen[number]
    if not differs(removed):
        return [f"{name}: still refused identically with its guard(s) removed "
                f"({'; '.join(str(site) for _, site in numbered)}): another check refuses this input the same "
                "way. Choose an input that only the guard refuses, or find that check and declare both"]
    if len(numbered) > 1:
        for number, site in numbered:
            if differs({key: item for key, item in removed.items() if key != number}):
                return [f"{name}: guard at {site} does not refuse this input on its own (the vector is red when "
                        "only the others are removed); it is not a second guard"]
    return []


def guard_removal_problems(document: dict, scripts: Path) -> list[str]:
    """Remove every refusal vector's guards in an instrumented copy of ``scripts``; each must go red."""
    stem = document["stem"]
    source = (scripts / f"{stem}.py").read_text(encoding="utf-8")
    sites, problems = guard_sites(document, source)
    if problems:
        return problems
    numbers = {key: number for number, key in enumerate(sites)}
    probe, missing = GuardProbe(), object()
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
            for vector in document["vectors"]:
                numbered = [(numbers[text, occurrence], sites[text, occurrence])
                            for text, occurrence in vector["guards"]]
                if numbered:
                    problems += _vector_removal_problems(module, probe, vector, numbered)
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


def _header_end(node: ast.stmt) -> int:
    """The last line of a statement's own code: all of a simple one, the header of a compound one."""
    body = getattr(node, "body", None)
    if not body:
        return node.end_lineno
    first = body[0]
    start = min([first.lineno, *(item.lineno for item in getattr(first, "decorator_list", []))])
    return max(node.lineno, start - 1)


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


def executed_lines(module: ModuleType, vectors: list[dict]) -> set[int]:
    """The lines of ``module``'s own file that running ``vectors`` executes."""
    path, hit = module.__file__, set()

    def local(frame: Any, event: str, argument: Any) -> Any:
        if event == "line":
            hit.add(frame.f_lineno)
        return local

    def tracer(frame: Any, event: str, argument: Any) -> Any:
        return local if frame.f_code.co_filename == path else None

    previous = sys.gettrace()
    sys.settrace(tracer)
    try:
        for vector in vectors:
            conformance.run_vector(module, vector)
    finally:
        sys.settrace(previous)
    return hit


def coverage_record(document_vectors: list[dict], excluded: dict[str, str], unreached: list[tuple], source: str,
                    module: ModuleType) -> tuple[dict, list[str]]:
    """The ``coverage`` header for these vectors, and what keeps it from being complete."""
    index = SourceIndex(source)
    statements = statement_lines(index, excluded)
    hit = executed_lines(module, document_vectors)
    executed = {line for line, node in statements.items()
                if any(item in hit for item in range(line, _header_end(node) + 1))}
    problems, declared, entries = [], set(), []
    for text, occurrence, reason in unreached:
        try:
            line = index.line_of(index.find(text, occurrence))
        except BasisProblem as problem:
            problems.append(f"unreached {problem}")
            continue
        node = statements.get(line)
        if node is None:
            problems.append(f"unreached {text!r} (line {line}) does not start a statement inside a function the "
                            "vectors must execute")
            continue
        lines = sorted(item for item in statements if line <= item <= node.end_lineno)
        ran = [item for item in lines if item in executed]
        if ran or declared & set(lines):
            problems.append(f"unreached {text!r} (lines {lines[0]}-{lines[-1]}): "
                            + (f"lines {ran} are executed by the vectors" if ran else "declared twice")
                            + "; declare only statements no vector runs")
            continue
        declared |= set(lines)
        entries.append({"text": text, "occurrence": occurrence, "reason": reason, "lines": lines})
    missed = sorted(set(statements) - executed - declared)
    if missed:
        shown = [f"line {line}: {index.lines[line - 1].strip()[:100]}" for line in missed[:LISTED_LINES]]
        more = f"; and {len(missed) - LISTED_LINES} more" if len(missed) > LISTED_LINES else ""
        problems.append(f"{len(missed)} of {len(statements)} statement lines are executed by no vector; add vectors "
                        f"that run them (a line no input can reach is declared with CASES.unreached): "
                        + "; ".join(shown) + more)
    return {"statements": len(statements), "executed": len(executed), "unreached": entries}, problems


def coverage_problems(document: dict, source: str, module: ModuleType) -> list[str]:
    """Does the stored ``coverage`` header describe these vectors run against ``source``?"""
    unreached = [(entry["text"], entry["occurrence"], entry["reason"]) for entry in document["coverage"]["unreached"]]
    record, problems = coverage_record(document["vectors"], document["surface"]["excluded"], unreached, source,
                                       module)
    if not problems and conformance.canonical(record) != conformance.canonical(document["coverage"]):
        problems.append(f"coverage header {conformance.canonical(document['coverage'])[:200]} is not what the "
                        f"vectors execute: {conformance.canonical(record)[:200]}")
    return problems


# --------------------------------------------------------------------------- own source

OWN_SOURCE_RULE = ("vectors are captured only from a commit where the stem holds its own source, because the basis "
                   "is read from the scripts directory alone. Use the last commit on the default branch before the "
                   "stem's code moved; after that its vectors change only through the ledger")


def import_problems(stem: str, source: str, scripts: Path) -> list[str]:
    """Imports of the basis stem that reach outside the standard library and its sibling scripts."""
    problems = []
    for node in ast.walk(ast.parse(source)):
        names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                 else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
        for name in names:
            top = name.split(".")[0]
            if top not in sys.stdlib_module_names and not (scripts / f"{top}.py").is_file():
                problems.append(f"{stem}.py imports {name} at the basis, from outside the scripts directory")
    return problems


def own_source_problems(document: dict, source: str, scripts: Path) -> list[str]:
    """What keeps the basis stem from holding the behaviour the vectors record."""
    surface, stem = document["surface"], document["stem"]
    defined = conformance.public_surface(source)
    problems = [f"{name} is not defined in {stem}.py at the basis (it is imported or re-exported there)"
                for name in sorted(set(surface["covered"]) | set(surface["excluded"])) if name not in defined]
    problems += import_problems(stem, source, scripts)
    return [*problems, OWN_SOURCE_RULE] if problems else []
