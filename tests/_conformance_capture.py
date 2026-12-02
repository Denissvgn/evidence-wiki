"""Capture a stem's conformance vectors from a named basis commit. Run by hand, never from a test.

    .venv/bin/python -m tests._conformance_capture --stem _computation_expression --basis <commit>

The stem is read from ``git archive <basis> workspace-template/scripts`` -- not from the
working tree -- so an expectation always describes the named commit. Inputs and intent
come from ``tests/fixtures/core-conformance/<stem>.cases.py`` in the working tree.

The tool refuses, and writes nothing, when:

* it is imported inside a pytest process (a test must never be able to regenerate);
* a case's declared intent (value, or refusal class and message) differs from what the
  basis does;
* a case gives different outcomes on two runs;
* the stem's public surface is not fully covered or excluded by the cases;
* an id already in the vector file would get different inputs or a different
  expectation. Changing a frozen expectation means deleting that case and adding a new
  one under a new id, which a reviewer sees.
"""

from __future__ import annotations

import os
import sys

if "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ:
    raise RuntimeError("conformance capture never runs inside pytest; tests compare against stored vectors only")

import argparse  # noqa: E402
import dataclasses  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import platform  # noqa: E402
import subprocess  # noqa: E402
import tarfile  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from types import ModuleType  # noqa: E402
from typing import Any  # noqa: E402

from tests import _conformance as conformance  # noqa: E402


@dataclasses.dataclass(frozen=True)
class StemObject:
    """A stand-in for an instance of a dataclass the stem defines, built in each target."""

    name: str
    fields: tuple[tuple[str, Any], ...]


def obj(name: str, **fields: Any) -> StemObject:
    """``obj("Value", value=Decimal("1"))`` -- an instance of the stem's ``Value``."""
    return StemObject(name, tuple(fields.items()))


@dataclasses.dataclass(frozen=True)
class Receiver:
    args: tuple
    kwargs: dict


def new(*args: Any, **kwargs: Any) -> Receiver:
    """The constructor call that builds a method vector's receiver."""
    return Receiver(args, kwargs)


#: Call the method on the class itself (static and class methods).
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
    """The input record for one stem: what to call, and what kind of outcome is intended."""

    def __init__(self, stem: str, module: str) -> None:
        self.stem, self.module = stem, module
        self.cases: list[Case] = []
        self.excluded: dict[str, str] = {}

    def exclude(self, target: str, reason: str) -> None:
        self.excluded[target] = reason

    def _add(self, case: Case) -> None:
        if case.kind == "method" and case.receiver is None:
            raise ValueError(f"{case.id}: a method case needs receiver=new(...) or receiver=ON_CLASS")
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


class CaptureRefused(RuntimeError):
    pass


def materialize(value: Any, module: ModuleType) -> Any:
    """Replace ``StemObject`` stand-ins with real instances of the basis stem's classes."""
    if isinstance(value, StemObject):
        cls = getattr(module, value.name)
        return cls(**{key: materialize(item, module) for key, item in value.fields})
    if type(value) is list:
        return [materialize(item, module) for item in value]
    if type(value) is tuple:
        return tuple(materialize(item, module) for item in value)
    if type(value) is dict:
        return {materialize(key, module): materialize(item, module) for key, item in value.items()}
    if type(value) in (set, frozenset):
        return type(value)(materialize(item, module) for item in value)
    return value


def _encoded_arguments(args: tuple, kwargs: dict, module: ModuleType) -> tuple[list, dict]:
    return ([conformance.encode(materialize(item, module), module) for item in args],
            {key: conformance.encode(materialize(item, module), module) for key, item in kwargs.items()})


def build_vector(case: Case, module: ModuleType) -> dict:
    args, kwargs = _encoded_arguments(case.args, case.kwargs, module)
    receiver = None
    if case.receiver is not None and case.receiver is not ON_CLASS:
        receiver_args, receiver_kwargs = _encoded_arguments(case.receiver.args, case.receiver.kwargs, module)
        receiver = {"args": receiver_args, "kwargs": receiver_kwargs}
    vector = {"id": case.id, "kind": case.kind, "target": case.target, "receiver": receiver,
              "args": args, "kwargs": kwargs, "guard": case.guard, "expect": None}
    first = conformance.run_vector(module, vector)
    second = conformance.run_vector(module, vector)
    if conformance.canonical(first) != conformance.canonical(second):
        raise CaptureRefused(f"{case.id}: two runs disagree; the outcome is not deterministic")
    if case.raises is None:
        if "refusal" in first:
            raise CaptureRefused(f"{case.id}: declared a value but the basis refuses: {first['refusal']['class']} "
                                 f"{first['refusal']['message']!r}")
    else:
        refusal = first.get("refusal")
        if refusal is None:
            raise CaptureRefused(f"{case.id}: declared a refusal but the basis returns a value")
        if (refusal["class"], refusal["message"]) != (case.raises, case.message):
            raise CaptureRefused(f"{case.id}: declared {case.raises} {case.message!r}, the basis raises "
                                 f"{refusal['class']} {refusal['message']!r}")
    vector["expect"] = first
    return vector


def frozen(vector: dict) -> str:
    """Everything a recapture may not change for an existing id: all but the guard's wording."""
    return conformance.canonical({key: item for key, item in vector.items() if key != "guard"})


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(conformance.REPO_ROOT), *args], check=True,
                          capture_output=True).stdout


def load_cases(stem: str) -> Cases:
    path = conformance.cases_path(stem)
    spec = importlib.util.spec_from_file_location(f"conformance_cases_{stem}", path)
    if spec is None or spec.loader is None:
        raise CaptureRefused(f"cannot read {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cases = getattr(module, "CASES", None)
    if not isinstance(cases, Cases) or cases.stem != stem:
        raise CaptureRefused(f"{path.name} must define CASES = Cases({stem!r}, ...)")
    return cases


def capture(stem: str, basis: str) -> Path:
    commit = git("rev-parse", "--verify", "--end-of-options", f"{basis}^{{commit}}").decode("ascii").strip()
    tree = git("rev-parse", "--verify", "--end-of-options", f"{commit}^{{tree}}").decode("ascii").strip()
    cases = load_cases(stem)
    archive = git("archive", "--format=tar", commit, "--", conformance.SOURCE_TREE)
    with tempfile.TemporaryDirectory(prefix="conformance-basis-") as scratch:
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(scratch, filter="data")
        scripts = Path(scratch) / conformance.SOURCE_TREE
        source_path = scripts / f"{stem}.py"
        if not source_path.is_file():
            raise CaptureRefused(f"{stem}.py does not exist at {commit}")
        module = conformance.ScriptTree("basis", scripts).load(stem)
        vectors, mismatches = [], []
        for case in cases.cases:
            try:
                vectors.append(build_vector(case, module))
            except CaptureRefused as mismatch:
                mismatches.append(str(mismatch))
        if mismatches:
            raise CaptureRefused("\n  " + "\n  ".join(mismatches))
        source = source_path.read_text(encoding="utf-8")
        source_sha256 = hashlib.sha256(source_path.read_bytes()).hexdigest()
    document = {
        "format": conformance.FORMAT, "format_version": conformance.FORMAT_VERSION,
        "stem": stem, "module": cases.module,
        "capture": {"commit": commit, "tree": tree, "python": platform.python_version(),
                    "implementation": sys.implementation.name, "source": f"{conformance.SOURCE_TREE}/{stem}.py",
                    "source_sha256": source_sha256,
                    "cases_sha256": conformance.sha256_file(conformance.cases_path(stem))},
        "surface": {"covered": sorted({case.target for case in cases.cases}), "excluded": dict(sorted(cases.excluded.items()))},
        "vectors": vectors,
    }
    raw = conformance.render_file(document)
    path = conformance.VECTOR_DIR / f"{stem}.json"
    parsed = conformance.parse_document(raw, name=path.name)
    problems = conformance.surface_problems(parsed, source)
    if problems:
        raise CaptureRefused("; ".join(problems))
    if path.exists():
        previous = {vector["id"]: frozen(vector)
                    for vector in conformance.parse_document(path.read_bytes(), name=path.name)["vectors"]}
        changed = [vector["id"] for vector in vectors
                   if vector["id"] in previous and previous[vector["id"]] != frozen(vector)]
        if changed:
            raise CaptureRefused(f"frozen vectors would change: {changed}; give a changed case a new id")
    path.write_bytes(raw)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--stem", required=True)
    parser.add_argument("--basis", required=True, help="commit the expectations are captured from")
    options = parser.parse_args(argv)
    try:
        path = capture(options.stem, options.basis)
    except CaptureRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    document = conformance.parse_document(path.read_bytes(), name=path.name)
    refusals = sum("refusal" in vector["expect"] for vector in document["vectors"])
    print(f"wrote {path.relative_to(conformance.REPO_ROOT)}: {len(document['vectors'])} vectors "
          f"({len(document['vectors']) - refusals} value, {refusals} refusal) from {document['capture']['commit']}")
    return 0


if __name__ == "__main__":
    # Cases files import this module by its package name; run that copy so their
    # ``Cases`` objects and this tool's are the same class.
    from tests._conformance_capture import main as package_main

    raise SystemExit(package_main())
