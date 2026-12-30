"""The cases API: what a stem's ``<stem>.cases.py`` declares, and how vectors are built from it.

A cases file names inputs and the *intended* outcome of each: a value, or a refusal of
a given class with a given message and the guards (verbatim fragments of the stem's
source) that produce it. It never names an expected value. The capture tool builds
vectors from it; every test run reads it again and cross-checks the vector file
against it, so a reworded refusal or a vector the cases do not declare cannot pass.

Nothing here runs git or writes files.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

from tests import _conformance as conformance


@dataclasses.dataclass(frozen=True)
class StemObject:
    """A stand-in for an instance of a dataclass the stem defines, built in each target."""

    name: str
    fields: tuple[tuple[str, Any], ...]


def obj(name: str, **fields: Any) -> StemObject:
    """``obj("Value", value=Decimal("1"))`` -- an instance of the stem's ``Value``."""
    return StemObject(name, tuple(fields.items()))


@dataclasses.dataclass(frozen=True, eq=False)
class Receiver:
    args: tuple
    kwargs: dict


def new(*args: Any, **kwargs: Any) -> Receiver:
    """The constructor call that builds a method vector's receiver (a dataclass instance)."""
    return Receiver(args, kwargs)


#: Call the method on the class itself (static and class methods), with no receiver.
ON_CLASS = Receiver((), {})


@dataclasses.dataclass(frozen=True)
class FunctionRef:
    """A stand-in for a module-level function of the stem or of a script beside it, found in each target."""

    name: str
    script: str | None


def function(name: str, *, script: str | None = None) -> FunctionRef:
    """``function("qualify", script="_snapshot_qualifications")`` -- that function, passed as an argument.

    Without ``script`` the function is the stem's own. It is recorded by reference
    and looked up in every tree the vectors run against.
    """
    return FunctionRef(name, script)


@dataclasses.dataclass(frozen=True, eq=False)
class Answer:
    kind: str
    parts: tuple


def returns(value: Any) -> Answer:
    """What a stub hands back: ``stub(returns({"ok": True}))``."""
    return Answer("returns", (value,))


def raises(class_ref: str, *args: Any) -> Answer:
    """What a stub raises: ``stub(raises("builtins.ValueError", "bad"))``; a class of builtins or ``stem.X``."""
    return Answer("raises", (class_ref, args))


@dataclasses.dataclass(frozen=True, eq=False)
class Call:
    args: tuple
    kwargs: dict


def call(*args: Any, **kwargs: Any) -> Call:
    """One call a stub knows, for ``answers``: ``(call("a", strict=True), returns(1))``."""
    return Call(args, kwargs)


def answers(*table: tuple[Call, Answer]) -> Answer:
    """A stub that answers these calls and no other: any other call leaves the vector without an outcome."""
    if not table or not all(type(entry) is tuple and len(entry) == 2 and isinstance(entry[0], Call)
                            and isinstance(entry[1], Answer) and entry[1].kind != "answers" for entry in table):
        raise ValueError("answers(...) takes pairs of call(...) and returns(...) or raises(...)")
    return Answer("answers", table)


@dataclasses.dataclass(frozen=True, eq=False)
class StubSpec:
    answer: Answer
    calls: bool


def stub(answer: Answer, *, calls: bool = True) -> StubSpec:
    """A callable argument whose behaviour is this data: ``returns``, ``raises`` or ``answers``.

    With ``calls`` (the default) the calls the stub receives, with their arguments,
    become part of the vector's outcome. Pass ``calls=False`` where they are beside
    the point or cannot be recorded.
    """
    if not isinstance(answer, Answer) or type(calls) is not bool:
        raise ValueError("stub(...) takes returns(...), raises(...) or answers(...), and calls=True or False")
    return StubSpec(answer, calls)


@dataclasses.dataclass
class Case:
    kind: str
    target: str
    slug: str
    args: tuple
    kwargs: dict
    receiver: Receiver | None
    raises: str | None = None
    message: str | None = None
    guards: tuple[tuple[str, int | None], ...] = ()
    setup: tuple[tuple[str, int | None, str], ...] = ()
    backstops: tuple[tuple[str, int | None], ...] = ()
    beyond: str | None = None
    needs: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return f"{self.target}:{self.slug}"


def needed(needs: str | tuple | list | None, where: str) -> tuple[str, ...]:
    """The distributions a case cannot run without, as the sorted names a vector records."""
    if needs is not None and type(needs) not in (str, list, tuple):
        raise ValueError(f"{where}: needs= is the name of a distribution, or a list of names")
    names = (needs,) if type(needs) is str else tuple(needs or ())
    if not all(type(name) is str and name == name.strip() and name for name in names):
        raise ValueError(f"{where}: needs= is the name of a distribution, or a list of names")
    return tuple(sorted(set(names)))


def site(fragment: Any, where: str) -> tuple[str, int | None]:
    """A source fragment as written in a cases file: ``"text"``, or ``("text", n)`` for its n-th occurrence."""
    text, occurrence = fragment if type(fragment) is tuple and len(fragment) == 2 else (fragment, None)
    try:
        conformance._validate_site(text, occurrence, where)
    except conformance.VectorFormatError as error:
        raise ValueError(str(error)) from None
    return text, occurrence


class Cases:
    """The input record for one stem. Its test module follows from the stem's name."""

    def __init__(self, stem: str) -> None:
        self.stem, self.module = stem, conformance.module_for(stem)
        self.cases: list[Case] = []
        self.excluded: dict[str, str] = {}
        self.refusal_only_reasons: dict[str, str] = {}
        self.unreached_lines: list[tuple[str, int | None, str]] = []
        self.ledger: list[tuple[str, str, str]] = []

    def exclude(self, target: str, reason: str) -> None:
        """Leave a public name without vectors; ``reason`` is '<category>: <why>'."""
        conformance.check_reason(reason, f"exclude({target})", categories=conformance.EXCLUSION_CATEGORIES)
        self.excluded[target] = reason

    def refusal_only(self, target: str, reason: str) -> None:
        """Allow a covered callable to have refusal vectors only."""
        conformance.check_reason(reason, f"refusal_only({target})")
        self.refusal_only_reasons[target] = reason

    def unreached(self, fragment: str | tuple[str, int], reason: str) -> None:
        """Declare the statement starting at ``fragment`` (with everything inside it) run by no vector."""
        conformance.check_reason(reason, f"unreached({fragment!r})", categories=conformance.UNREACHED_CATEGORIES)
        self.unreached_lines.append((*site(fragment, f"unreached({fragment!r})"), reason))

    def retire(self, vector_id: str, reason: str) -> None:
        """Record that a vector on the default branch is withdrawn. The entry is permanent."""
        conformance.check_reason(reason, f"retire({vector_id})")
        self.ledger.append(("retire", vector_id, reason))

    def restate(self, vector_id: str, reason: str) -> None:
        """Record that a vector on the default branch was captured again. The entry is permanent."""
        conformance.check_reason(reason, f"restate({vector_id})")
        self.ledger.append(("restate", vector_id, reason))

    def _add(self, case: Case) -> None:
        conformance.check_vector_id(case.target, case.id)
        if case.kind == "method" and case.receiver is None:
            raise ValueError(f"{case.id}: a method case needs receiver=new(...) or receiver=ON_CLASS")
        if case.raises is not None and conformance.CLASS_REF.fullmatch(case.raises) is None:
            raise ValueError(f"{case.id}: raises= is a class reference such as 'stem.Error' or 'builtins.KeyError'")
        if len(set(case.guards)) != len(case.guards):
            raise ValueError(f"{case.id}: the same guard twice")
        for name in [*case.kwargs, *(case.receiver.kwargs if case.receiver is not None else ())]:
            if type(name) is not str or not name.isidentifier():
                raise ValueError(f"{case.id}: keyword argument name {name!r} is not an identifier")
        if any(existing.id == case.id for existing in self.cases):
            raise ValueError(f"{case.id}: duplicate id")
        self.cases.append(case)

    def value(self, target: str, slug: str, *, args: tuple | list = (), kwargs: dict | None = None,
              receiver: Receiver | None = None, needs: str | tuple | list | None = None) -> None:
        """``needs`` names a distribution this case cannot run without; see *Vectors that need a distribution*."""
        kind = "method" if "." in target else "call"
        self._add(Case(kind, target, slug, tuple(args), dict(kwargs or {}), receiver,
                       needs=needed(needs, f"{target}:{slug}")))

    def refusal(self, target: str, slug: str, *, raises: str, message: str, guard: str | tuple | list,
                backstop: str | tuple | list = (), setup: tuple | list = (), beyond: str | None = None,
                args: tuple | list = (), kwargs: dict | None = None, receiver: Receiver | None = None,
                needs: str | tuple | list | None = None) -> None:
        """``guard`` is the fragment that refuses this input, or a list when several run and refuse together.

        ``backstop`` names, in the order they would run, checks that do not run in this
        call but refuse the input identically once the guard is removed.
        ``setup`` is ``(fragment, reason)``, or a list of such pairs: lines the refusal
        depends on that are not where it comes from (a trap set earlier, a flag cleared).
        ``beyond`` is ``"effectful: <what>"`` when the code after the guard reads or
        changes something outside the arguments: the guard is then never removed.
        """
        kind, where = "method" if "." in target else "call", f"{target}:{slug}"
        guards = tuple(site(item, f"{where} guard") for item in (guard if type(guard) is list else [guard]))
        if not guards:
            raise ValueError(f"{where}: a refusal names at least one guard")
        backstops = tuple(site(item, f"{where} backstop")
                          for item in (backstop if type(backstop) is list else [backstop] if backstop else []))
        if beyond is not None:
            try:
                conformance.check_reason(beyond, f"{where} beyond", categories=("effectful",))
            except conformance.VectorFormatError as error:
                raise ValueError(str(error)) from None
            if backstops:
                raise ValueError(f"{where}: a backstop is shown by removing the guard, which beyond= rules out")
        prepared = []
        for item in (setup if type(setup) is list else [setup] if setup else []):
            if type(item) is not tuple or len(item) != 2:
                raise ValueError(f"{where}: setup= is (fragment, reason) or a list of such pairs")
            try:
                conformance.check_reason(item[1], f"{where} setup")
            except conformance.VectorFormatError as error:
                raise ValueError(str(error)) from None
            prepared.append((*site(item[0], f"{where} setup"), item[1]))
        if len({entry[:2] for entry in prepared} | set(guards) | set(backstops)) != (len(prepared) + len(guards)
                                                                                      + len(backstops)):
            raise ValueError(f"{where}: the same fragment is named twice among guard=, backstop= and setup=")
        self._add(Case(kind, target, slug, tuple(args), dict(kwargs or {}), receiver, raises, message, guards,
                       tuple(prepared), backstops, beyond, needed(needs, where)))

    def constant(self, target: str, slug: str = "value") -> None:
        """``slug`` names the outcome of a constant whose earlier one was withdrawn: its id cannot return."""
        self._add(Case("constant", target, slug, (), {}, None))


def load_cases(stem: str, path: Path | None = None) -> Cases:
    """Execute ``<stem>.cases.py`` afresh under a private name, which is unbound again afterwards."""
    path = path or conformance.cases_path(stem)
    if not path.is_file():
        raise conformance.VectorFormatError(f"cannot read {path}")
    name = f"conformance_cases_{stem}"
    module = ModuleType(name)
    module.__file__ = str(path)
    held = sys.modules.get(name)
    sys.modules[name] = module
    try:
        # Compiled from the bytes on disk, never taken from a bytecode cache: a cache goes by the file's
        # size and its modification time in whole seconds, and an edit that changes one digit keeps both.
        exec(compile(path.read_bytes(), str(path), "exec", dont_inherit=True), vars(module))  # noqa: S102
    finally:
        if held is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = held
    cases = getattr(module, "CASES", None)
    if not isinstance(cases, Cases) or cases.stem != stem:
        raise conformance.VectorFormatError(f"{path.name} must define CASES = Cases({stem!r}, ...)")
    return cases


def materialize(value: Any, module: ModuleType) -> Any:
    """Replace ``StemObject`` stand-ins with real instances of ``module``'s classes."""
    if isinstance(value, StemObject):
        return getattr(module, value.name)(**{key: materialize(item, module) for key, item in value.fields})
    if isinstance(value, FunctionRef):
        return conformance.stem_function(module, value.script or Path(module.__file__).stem, value.name)
    if isinstance(value, StubSpec):
        definition = [_answer_tree(value.answer, module), [] if value.calls else None]
        conformance.check_value({"$stub": definition}, "stub", output=False)
        return conformance.Stub(definition, module)
    if type(value) is list:
        return [materialize(item, module) for item in value]
    if type(value) is tuple:
        return tuple(materialize(item, module) for item in value)
    if type(value) is dict:
        return {materialize(key, module): materialize(item, module) for key, item in value.items()}
    if type(value) in (set, frozenset):
        return type(value)(materialize(item, module) for item in value)
    return value


def _answer_tree(answer: Answer, module: ModuleType) -> list:
    """The stored form of a stub's behaviour."""
    def stored(item: Any) -> Any:
        return conformance.encode(materialize(item, module), module)

    if answer.kind == "returns":
        return ["returns", stored(answer.parts[0])]
    if answer.kind == "raises":
        return ["raises", answer.parts[0], [stored(item) for item in answer.parts[1]]]
    return ["answers", [[[stored(item) for item in known.args],
                         [[key, stored(item)] for key, item in known.kwargs.items()],
                         _answer_tree(reply, module)] for known, reply in answer.parts]]


def _encoded(args: tuple, kwargs: dict, module: ModuleType) -> tuple[list, list]:
    """Encoded arguments; keyword arguments as pairs, in the order the case wrote them."""
    return ([conformance.encode(materialize(item, module), module) for item in args],
            [[key, conformance.encode(materialize(item, module), module)] for key, item in kwargs.items()])


def case_vector(case: Case, module: ModuleType) -> dict:
    """The stored form of a case's inputs, with ``expect`` still empty."""
    args, kwargs = _encoded(case.args, case.kwargs, module)
    receiver = None
    if case.receiver is not None and case.receiver is not ON_CLASS:
        receiver_args, receiver_kwargs = _encoded(case.receiver.args, case.receiver.kwargs, module)
        receiver = {"args": receiver_args, "kwargs": receiver_kwargs}
    return {"id": case.id, "kind": case.kind, "target": case.target, "receiver": receiver,
            "args": args, "kwargs": kwargs, "guards": [list(guard) for guard in case.guards],
            "backstops": [list(guard) for guard in case.backstops], "beyond": case.beyond,
            "setup": [list(entry) for entry in case.setup], "expect": None,
            **({"needs": list(case.needs)} if case.needs else {})}


def intent_problems(case: Case, outcome: dict) -> list[str]:
    """Does an observed (or stored) outcome have the kind, class and message the case declares?"""
    refusal = outcome.get("refusal")
    if case.raises is None:
        if refusal is not None:
            return [f"{case.id}: declared a value but the outcome is a refusal {refusal['class']} "
                    f"{conformance.text_of(refusal['message'])!r}"]
        return []
    if refusal is None:
        return [f"{case.id}: declared a refusal but the outcome is a value"]
    message = conformance.text_of(refusal["message"])
    if (refusal["class"], message) != (case.raises, case.message):
        return [f"{case.id}: declared {case.raises} {case.message!r}, the outcome is {refusal['class']} {message!r}"]
    return []


def surface_record(cases: Cases) -> dict:
    return {"covered": sorted({case.target for case in cases.cases}),
            "excluded": dict(sorted(cases.excluded.items())),
            "refusal_only": dict(sorted(cases.refusal_only_reasons.items()))}


def cases_problems(document: dict, cases: Cases, module: ModuleType) -> list[str]:
    """Everything in the vector file that its cases file does not declare."""
    problems = []
    if document["surface"] != surface_record(cases):
        problems.append("surface (covered, excluded, refusal_only) differs from the cases file")
    stored = [(entry["text"], entry["occurrence"], entry["reason"]) for entry in document["coverage"]["unreached"]]
    if stored != cases.unreached_lines:
        problems.append("coverage.unreached differs from the cases file's unreached declarations")
    declared = [(action, vector_id, reason) for action, vector_id, reason in cases.ledger]
    stored = [(entry["action"], entry["id"], entry["reason"]) for entry in document["ledger"]]
    if declared != stored:
        problems.append("ledger differs from the cases file's retire/restate entries")
    by_id = {vector["id"]: vector for vector in document["vectors"]}
    case_ids = [case.id for case in cases.cases]
    if case_ids != list(by_id):
        missing, extra = sorted(set(case_ids) - set(by_id)), sorted(set(by_id) - set(case_ids))
        problems.append(f"the vector file was not captured from this cases file (cases without a vector: "
                        f"{missing[:5]}; vectors without a case: {extra[:5]}"
                        + ("; same ids, different order" if not missing and not extra else "")
                        + "). Run the capture command after every edit of the cases file; a case whose vector is "
                        "on the default branch stays, under its id")
    for case in cases.cases:
        vector = by_id.get(case.id)
        if vector is None:
            continue
        try:
            declared = case_vector(case, module)
        except Exception as error:  # the file was captured from other cases, or from none
            problems.append(f"{case.id}: its inputs cannot be built or recorded ({type(error).__name__}: {error})")
            continue
        declared_inputs = conformance.canonical({key: item for key, item in declared.items() if key != "expect"})
        stored_inputs = conformance.canonical({key: item for key, item in vector.items() if key != "expect"})
        if declared_inputs != stored_inputs:
            problems.append(f"{case.id}: stored inputs or guards differ from the cases file")
        problems += intent_problems(case, vector["expect"])
    return problems


def build_vector(case: Case, module: ModuleType) -> tuple[dict | None, list[str]]:
    """Run one case twice against ``module`` and return its vector and any refusal to store it.

    A case whose inputs cannot be built or whose outcome cannot be recorded has no
    vector; the reason comes back under the case's id.
    """
    try:
        vector = case_vector(case, module)
    except RecursionError:
        return None, [f"{case.id}: its inputs nest deeper than {conformance.MAX_DEPTH} containers, the limit for a "
                      "recorded value"]
    except Exception as error:
        return None, [f"{case.id}: its inputs cannot be built or recorded ({type(error).__name__}: {error})"]
    trace: dict = {}
    try:
        first = conformance.run_vector(module, vector, trace)
        second = conformance.run_vector(module, vector)
    except conformance.Unencodable as error:
        return None, [f"{case.id}: its outcome cannot be recorded: {error}. Give the harness an encoding for that "
                      "type, or exclude the name as unencodable"]
    except conformance.VectorFormatError as error:
        return None, [str(error) if str(error).startswith(case.id) else f"{case.id}: {error}"]
    problems = []
    if conformance.canonical(first) != conformance.canonical(second):
        problems.append(f"{case.id}: two runs disagree; the outcome is not deterministic")
    problems += intent_problems(case, first)
    unstable = conformance.resource_problem(first)
    if unstable is not None:
        problems.append(f"{case.id}: {unstable}")
    if "refusal" in first and not trace.get("entered_stem"):
        problems.append(f"{case.id}: the refusal was raised before the stem ran (a call error, not stem behaviour)")
    vector["expect"] = first
    return vector, problems
