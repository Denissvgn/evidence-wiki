"""Capture or verify a stem's conformance vectors. Run by hand, never from a test.

    .venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit> [--ref origin/main]
    .venv/bin/python -m tests._conformance_capture --stem <stem> --verify-against origin/main

Capture reads the stem from ``git archive <basis> workspace-template/scripts`` -- never
from the working tree -- and the inputs and intent from ``<stem>.cases.py``. It refuses,
and writes nothing, when:

* it is imported inside a pytest process (a test must never be able to regenerate);
* the basis is not an ancestor of the default branch ref (a branch commit can vanish);
* a case's declared intent (value, or refusal class and message) differs from the basis,
  a refusal never entered the stem, a guard is not verbatim in the basis source, or a
  case gives different outcomes on two runs;
* the function list is incomplete;
* a fresh load of the basis, run in file order and in reverse, disagrees with a vector;
* a vector line committed at the merge base with the default branch would change or
  disappear without a ``retire``/``restate`` entry in the cases file. The working copy of
  the vector file is never the baseline, so deleting it overrides nothing.

``--verify-against`` writes nothing. It checks the file's history against the ref,
that the recorded basis is an ancestor of the ref, that the cases file agrees, and
recomputes every vector from the recorded basis.
"""

from __future__ import annotations

import os
import sys

if "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ:
    raise RuntimeError("conformance capture never runs inside pytest; tests compare against stored vectors only")

import argparse  # noqa: E402
import contextlib  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import platform  # noqa: E402
import tarfile  # noqa: E402
import tempfile  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402
from types import ModuleType  # noqa: E402

from tests import _conformance as conformance  # noqa: E402
from tests import _conformance_cases as cases_api  # noqa: E402


class CaptureRefused(RuntimeError):
    pass


def commit_of(ref: str) -> str:
    commit = conformance.resolve_commit(ref)
    if commit is None:
        raise CaptureRefused(f"{ref!r} does not name a commit here")
    return commit


def require_ancestor(basis: str, ref: str) -> None:
    if conformance.git("merge-base", "--is-ancestor", basis, commit_of(ref)).returncode != 0:
        raise CaptureRefused(f"basis {basis[:12]} is not an ancestor of {ref}; capture from a commit on the default "
                             "branch so the recorded commit survives a squash merge")


@contextlib.contextmanager
def basis_tree(commit: str) -> Iterator[Path]:
    archive = conformance.git("archive", "--format=tar", commit, "--", conformance.SOURCE_TREE)
    if archive.returncode != 0:
        raise CaptureRefused(f"git archive of {commit[:12]} failed: {archive.stderr.decode(errors='replace')}")
    with tempfile.TemporaryDirectory(prefix="conformance-basis-") as scratch:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as bundle:
            bundle.extractall(scratch, filter="data")
        yield Path(scratch) / conformance.SOURCE_TREE


def fresh_module(scripts: Path, stem: str) -> ModuleType:
    """A new module object for every call: the basis tree is outside the repository cache."""
    return conformance.ScriptTree("basis", scripts).load(stem)


def replay_problems(scripts: Path, stem: str, vectors: list[dict]) -> list[str]:
    """Run every vector in a fresh load, in file order and reversed; a stateful stem disagrees."""
    problems = []
    for order in (vectors, list(reversed(vectors))):
        module = fresh_module(scripts, stem)
        for vector in order:
            found = conformance.differences(vector["expect"], conformance.run_vector(module, vector))
            if found:
                problems.append(f"{vector['id']}: a fresh load disagrees ({found[0]}); the stem keeps state")
    return problems


def build_ledger(cases: cases_api.Cases, baseline: bytes | None) -> list[dict]:
    """Ledger entries already committed stay as they are; new ones record the line they replace."""
    committed = conformance.ledger_of(baseline) if baseline else []
    lines = conformance.vector_lines(baseline) if baseline else {}
    ledger = []
    for index, (action, vector_id, reason) in enumerate(cases.ledger):
        if index < len(committed):
            entry = committed[index]
            if (entry["action"], entry["id"], entry["reason"]) != (action, vector_id, reason):
                raise CaptureRefused(f"ledger entry {index} differs from the committed one; entries are permanent")
            ledger.append(entry)
            continue
        if vector_id not in lines:
            raise CaptureRefused(f"{action}({vector_id}): no such vector at the merge base")
        ledger.append({"action": action, "id": vector_id, "reason": reason,
                       "previous_sha256": hashlib.sha256(lines[vector_id].encode("ascii")).hexdigest()})
    if len(cases.ledger) < len(committed):
        raise CaptureRefused("committed ledger entries were removed from the cases file; entries are permanent")
    return ledger


def baseline_of(path: Path, ref: str) -> tuple[bytes | None, str]:
    base, reason = conformance.history_base(ref)
    if base is None:
        raise CaptureRefused(f"cannot find the committed baseline: {reason}")
    return conformance.committed_file(base, path), base


def capture(stem: str, basis: str, ref: str) -> Path:
    commit = commit_of(basis)
    require_ancestor(commit, ref)
    tree = conformance.git("rev-parse", "--verify", f"{commit}^{{tree}}").stdout.decode("ascii").strip()
    path = conformance.VECTOR_DIR / f"{stem}.json"
    baseline, base_commit = baseline_of(path, ref)
    cases = cases_api.load_cases(stem)
    with basis_tree(commit) as scripts:
        source_path = scripts / f"{stem}.py"
        if not source_path.is_file():
            raise CaptureRefused(f"{stem}.py does not exist at {commit}")
        source = source_path.read_text(encoding="utf-8")
        module = fresh_module(scripts, stem)
        vectors, problems = [], []
        for case in cases.cases:
            vector, found = cases_api.build_vector(case, module, source)
            vectors.append(vector)
            problems += found
        if problems:
            raise CaptureRefused("\n  " + "\n  ".join(problems))
        document = {
            "format": conformance.FORMAT, "format_version": conformance.FORMAT_VERSION,
            "stem": stem, "module": cases.module,
            "capture": {"commit": commit, "tree": tree, "python": platform.python_version(),
                        "implementation": sys.implementation.name,
                        "source": f"{conformance.SOURCE_TREE}/{stem}.py",
                        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest()},
            "surface": cases_api.surface_record(cases),
            "ledger": build_ledger(cases, baseline),
            "vectors": vectors,
        }
        raw = conformance.render_file(document)
        parsed = conformance.parse_document(raw, name=path.name)
        problems = (conformance.surface_problems(parsed, source, module)
                    + cases_api.cases_problems(parsed, cases, module)
                    + replay_problems(scripts, stem, vectors))
    if baseline is not None:
        problems += conformance.history_problems(baseline, raw)
    if problems:
        raise CaptureRefused(f"against merge base {base_commit[:12]}:\n  " + "\n  ".join(problems))
    path.write_bytes(raw)
    return path


def verify(stem: str, ref: str) -> list[str]:
    path = conformance.VECTOR_DIR / f"{stem}.json"
    document = conformance.parse_document(path.read_bytes(), name=path.name)
    commit = document["capture"]["commit"]
    require_ancestor(commit, ref)
    baseline, base_commit = baseline_of(path, ref)
    problems = conformance.history_problems(baseline, path.read_bytes()) if baseline is not None else []
    cases = cases_api.load_cases(stem)
    with basis_tree(commit) as scripts:
        source = (scripts / f"{stem}.py").read_text(encoding="utf-8")
        module = fresh_module(scripts, stem)
        problems += conformance.surface_problems(document, source, module)
        problems += conformance.guard_problems(document, source)
        problems += cases_api.cases_problems(document, cases, module)
        for vector in document["vectors"]:
            found = conformance.differences(vector["expect"], conformance.run_vector(module, vector))
            problems += [f"{vector['id']}: recomputed from {commit[:12]}: {item}" for item in found[:1]]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--stem", required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--basis", help="commit on the default branch the expectations are captured from")
    action.add_argument("--verify-against", metavar="REF", help="check the vector file against REF; write nothing")
    parser.add_argument("--ref", default=conformance.DEFAULT_REFS[0], help="the default branch ref (capture)")
    options = parser.parse_args(argv)
    try:
        if options.verify_against:
            problems = verify(options.stem, options.verify_against)
            for problem in problems:
                print(f"problem: {problem}", file=sys.stderr)
            print(f"{options.stem}: {'verified' if not problems else f'{len(problems)} problems'} against "
                  f"{options.verify_against}")
            return 1 if problems else 0
        path = capture(options.stem, options.basis, options.ref)
    except (CaptureRefused, conformance.VectorFormatError) as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    document = conformance.parse_document(path.read_bytes(), name=path.name)
    refusals = sum("refusal" in vector["expect"] for vector in document["vectors"])
    print(f"wrote {path.relative_to(conformance.REPO_ROOT)}: {len(document['vectors'])} vectors "
          f"({len(document['vectors']) - refusals} value, {refusals} refusal) from {document['capture']['commit']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
