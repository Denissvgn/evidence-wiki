"""The cases API: what a stem's ``<stem>.cases.py`` declares, and how vectors are built from it.

A cases file names inputs and the *intended* outcome of each: a value, or a refusal of
a given class with a given message and the guard (a verbatim fragment of the stem's
source) that produces it. It never names an expected value. The capture tool builds
vectors from it; every test run reads it again and cross-checks the vector file
against it, so a hand-edited expectation or a reworded refusal cannot pass.

Nothing here runs git or writes files, and nothing here refuses to run under pytest.
"""

from __future__ import annotations

import dataclasses
import importlib.util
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
    guard: str | None = None

    @property
    def id(self) -> str:
        return f"{self.target}:{self.slug}"


class Cases:
    """The input record for one stem."""

    def __init__(self, stem: str, module: str) -> None:
        self.stem, self.module = stem, module
        self.cases: list[Case] = []
        self.excluded: dict[str, str] = {}
        self.refusal_only_reasons: dict[str, str] = {}
        self.ledger: list[tuple[str, str, str]] = []

    def exclude(self, target: str, reason: str) -> None:
        """Leave a public name without vectors; ``reason`` is '<category>: <why>'."""
        conformance.check_reason(reason, f"exclude({target})", categories=conformance.EXCLUSION_CATEGORIES)
        self.excluded[target] = reason

    def refusal_only(self, target: str, reason: str) -> None:
        """Allow a covered callable to have refusal vectors only."""
        conformance.check_reason(reason, f"refusal_only({target})")
        self.refusal_only_reasons[target] = reason

    def retire(self, vector_id: str, reason: str) -> None:
        """Remove a vector that is already on the default branch. The entry is permanent."""
        conformance.check_reason(reason, f"retire({vector_id})")
        self.ledger.append(("retire", vector_id, reason))

    def restate(self, vector_id: str, reason: str) -> None:
        """Let a vector already on the default branch change. The entry is permanent."""
        conformance.check_reason(reason, f"restate({vector_id})")
        self.ledger.append(("restate", vector_id, reason))

    def _add(self, case: Case) -> None:
        conformance.check_vector_id(case.target, case.id)
        if case.kind == "method" and case.receiver is None:
            raise ValueError(f"{case.id}: a method case needs receiver=new(...) or receiver=ON_CLASS")
        if case.raises is not None and conformance.CLASS_REF.fullmatch(case.raises) is None:
            raise ValueError(f"{case.id}: raises= is a class reference such as 'stem.Error' or 'builtins.KeyError'")
        if case.guard is not None and len(case.guard.strip()) < conformance.MIN_GUARD:
            raise ValueError(f"{case.id}: guard= quotes at least {conformance.MIN_GUARD} characters of the stem")
        if any(existing.id == case.id for existing in self.cases):
            raise ValueError(f"{case.id}: duplicate id")
        self.cases.append(case)

    def value(self, target: str, slug: str, *, args: tuple | list = (), kwargs: dict | None = None,
              receiver: Receiver | None = None) -> None:
        kind = "method" if "." in target else "call"
        self._add(Case(kind, target, slug, tuple(args), dict(kwargs or {}), receiver))

    def refusal(self, target: str, slug: str, *, raises: str, message: str, guard: str,
                args: tuple | list = (), kwargs: dict | None = None, receiver: Receiver | None = None) -> None:
        kind = "method" if "." in target else "call"
        self._add(Case(kind, target, slug, tuple(args), dict(kwargs or {}), receiver, raises, message, guard))

    def constant(self, target: str) -> None:
        self._add(Case("constant", target, "value", (), {}, None))


def load_cases(stem: str, path=None) -> Cases:
    """Execute ``<stem>.cases.py`` under a private name; nothing is left in ``sys.modules``."""
    path = path or conformance.cases_path(stem)
    spec = importlib.util.spec_from_file_location(f"conformance_cases_{stem}", path)
    if spec is None or spec.loader is None or not path.is_file():
        raise conformance.VectorFormatError(f"cannot read {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cases = getattr(module, "CASES", None)
    if not isinstance(cases, Cases) or cases.stem != stem:
        raise conformance.VectorFormatError(f"{path.name} must define CASES = Cases({stem!r}, ...)")
    return cases


def materialize(value: Any, module: ModuleType) -> Any:
    """Replace ``StemObject`` stand-ins with real instances of ``module``'s classes."""
    if isinstance(value, StemObject):
        return getattr(module, value.name)(**{key: materialize(item, module) for key, item in value.fields})
    if type(value) is list:
        return [materialize(item, module) for item in value]
    if type(value) is tuple:
        return tuple(materialize(item, module) for item in value)
    if type(value) is dict:
        return {materialize(key, module): materialize(item, module) for key, item in value.items()}
    if type(value) in (set, frozenset):
        return type(value)(materialize(item, module) for item in value)
    return value


def _encoded(args: tuple, kwargs: dict, module: ModuleType) -> tuple[list, dict]:
    return ([conformance.encode(materialize(item, module), module) for item in args],
            {key: conformance.encode(materialize(item, module), module) for key, item in kwargs.items()})


def case_vector(case: Case, module: ModuleType) -> dict:
    """The stored form of a case's inputs, with ``expect`` still empty."""
    args, kwargs = _encoded(case.args, case.kwargs, module)
    receiver = None
    if case.receiver is not None and case.receiver is not ON_CLASS:
        receiver_args, receiver_kwargs = _encoded(case.receiver.args, case.receiver.kwargs, module)
        receiver = {"args": receiver_args, "kwargs": receiver_kwargs}
    return {"id": case.id, "kind": case.kind, "target": case.target, "receiver": receiver,
            "args": args, "kwargs": kwargs, "guard": case.guard, "expect": None}


def intent_problems(case: Case, outcome: dict) -> list[str]:
    """Does an observed (or stored) outcome have the kind, class and message the case declares?"""
    refusal = outcome.get("refusal")
    if case.raises is None:
        if refusal is not None:
            return [f"{case.id}: declared a value but the outcome is a refusal {refusal['class']} "
                    f"{refusal['message']!r}"]
        return []
    if refusal is None:
        return [f"{case.id}: declared a refusal but the outcome is a value"]
    if (refusal["class"], refusal["message"]) != (case.raises, case.message):
        return [f"{case.id}: declared {case.raises} {case.message!r}, the outcome is {refusal['class']} "
                f"{refusal['message']!r}"]
    return []


def surface_record(cases: Cases) -> dict:
    return {"covered": sorted({case.target for case in cases.cases}),
            "excluded": dict(sorted(cases.excluded.items())),
            "refusal_only": dict(sorted(cases.refusal_only_reasons.items()))}


def cases_problems(document: dict, cases: Cases, module: ModuleType) -> list[str]:
    """Everything in the vector file that its cases file does not declare."""
    problems = []
    if document["module"] != cases.module:
        problems.append(f"module {document['module']!r} differs from the cases file's {cases.module!r}")
    if document["surface"] != surface_record(cases):
        problems.append("surface (covered, excluded, refusal_only) differs from the cases file")
    declared = [(action, vector_id, reason) for action, vector_id, reason in cases.ledger]
    stored = [(entry["action"], entry["id"], entry["reason"]) for entry in document["ledger"]]
    if declared != stored:
        problems.append("ledger differs from the cases file's retire/restate entries")
    by_id = {vector["id"]: vector for vector in document["vectors"]}
    case_ids = [case.id for case in cases.cases]
    if case_ids != list(by_id):
        missing, extra = sorted(set(case_ids) - set(by_id)), sorted(set(by_id) - set(case_ids))
        problems.append(f"vector ids differ from the cases (missing {missing[:5]}, not declared {extra[:5]}"
                        + (", order differs" if not missing and not extra else "") + ")")
    for case in cases.cases:
        vector = by_id.get(case.id)
        if vector is None:
            continue
        declared_inputs = conformance.canonical({key: item for key, item in case_vector(case, module).items()
                                                 if key != "expect"})
        stored_inputs = conformance.canonical({key: item for key, item in vector.items() if key != "expect"})
        if declared_inputs != stored_inputs:
            problems.append(f"{case.id}: stored inputs or guard differ from the cases file")
        problems += intent_problems(case, vector["expect"])
    return problems


def build_vector(case: Case, module: ModuleType, source: str) -> tuple[dict, list[str]]:
    """Run one case twice against ``module`` and return its vector and any refusal to store it."""
    vector = case_vector(case, module)
    trace: dict = {}
    first = conformance.run_vector(module, vector, trace)
    second = conformance.run_vector(module, vector)
    problems = []
    if conformance.canonical(first) != conformance.canonical(second):
        problems.append(f"{case.id}: two runs disagree; the outcome is not deterministic")
    problems += intent_problems(case, first)
    if "refusal" in first and not trace.get("entered_stem"):
        problems.append(f"{case.id}: the refusal was raised before the stem ran (a call error, not stem behaviour)")
    if case.guard is not None and case.guard not in source:
        problems.append(f"{case.id}: guard {case.guard!r} is not verbatim in the basis source")
    vector["expect"] = first
    return vector, problems
