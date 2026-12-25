"""Run the conformance vectors on an installed ``evidence-wiki-core``; ``qualify_core.py`` runs a copy of this file.

It runs with ``-I`` and ``-X pycache_prefix=<empty folder>`` in a folder outside the
checkout, so it executes the installed source files and no stored bytecode. Beside it
are copies of the vector runner and of the vector files, and no script. Its one argument
is a JSON file that names the checkout, the shipped scripts, the files that were built and
the public names this installation can import. It writes what ran, what was left out and
why, and what differed to ``report.json``; ``qualify_core.py`` judges it.
"""

from __future__ import annotations

import base64
import collections
import csv
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import sys
from pathlib import Path

PACKAGE = "evidence_wiki_core"
DISTRIBUTION = "evidence-wiki-core"


def check(condition: object, problem: str) -> None:
    if not condition:
        raise SystemExit(f"core vectors: {problem}")


def installed_files(environment: Path, built: dict[str, str]) -> set[Path]:
    """Every file of the installed package: the ones that were built, each as its RECORD row states it.

    ``built`` is the SHA-256 of each file of the package that the build tree holds. RECORD alone
    would accept what a second build, from the source archive, wrote differently.
    """
    distribution = importlib.metadata.distribution(DISTRIBUTION)
    site = Path(distribution.locate_file("")).resolve()
    check(site.is_relative_to(environment), f"{DISTRIBUTION} is installed in {site}, not in {environment}")
    # Read as text: ``distribution.files`` leaves out a row whose file is gone. pip lists the bytecode it
    # compiled without a hash; none of it is read here.
    record = site / f"{PACKAGE}-{distribution.version}.dist-info" / "RECORD"
    check(record.is_file(), f"{DISTRIBUTION} has no {record.name}")
    rows = {row[0]: row[1:] for row in csv.reader(record.read_text(encoding="utf-8").splitlines())
            if row[0].startswith(f"{PACKAGE}/") and "__pycache__" not in row[0].split("/")}
    found = {path.relative_to(site).as_posix() for path in (site / PACKAGE).rglob("*")
             if not path.is_dir() and "__pycache__" not in path.parts}
    check(rows and set(rows) == found, f"the package files are not the ones RECORD lists: {sorted(set(rows) ^ found)}")
    for name, row in rows.items():
        content = (site / name).read_bytes()
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode("ascii").rstrip("=")
        check(row == [f"sha256={digest}", str(len(content))], f"{name} does not match its RECORD row")
    installed = {name: hashlib.sha256((site / name).read_bytes()).hexdigest() for name in rows}
    differing = sorted(name for name in set(installed) | set(built) if installed.get(name) != built.get(name))
    check(not differing, f"the installed files are not the ones that were built: {differing}")
    return {site / name for name in rows}


def check_isolation(checkout: Path, scripts: list[str]) -> None:
    check(not any(Path(entry).resolve().is_relative_to(checkout) for entry in sys.path if entry),
          f"the checkout is importable: {sys.path}")
    for name in (*scripts, "evidence_wiki"):
        found = importlib.util.find_spec(name)
        check(found is None, f"{name} is importable from {found and found.origin}")


def check_public(public: dict[str, dict[str, list[str]]]) -> None:
    """Each public module declares exactly its mapped names, and each is the script's own object."""
    for name, names in public.items():
        module = importlib.import_module(f"{PACKAGE}.{name}")
        check(sorted(module.__all__) == sorted(names), f"{name} declares {sorted(module.__all__)}, not {sorted(names)}")
        for alias, (stem, original) in names.items():
            script = importlib.import_module(f"{PACKAGE}.{stem}")
            check(getattr(module, alias) is getattr(script, original), f"{name}.{alias} is not {stem}.{original}")


def check_origins(verified: set[Path]) -> None:
    for name, imported in list(sys.modules.items()):
        if name.split(".")[0] == PACKAGE:
            check(Path(imported.__file__).resolve() in verified, f"{name} was imported from {imported.__file__}")


def left_out(capture: dict, vector: dict, conformance, pinned: dict[str, str]) -> str | None:
    """Why ``vector`` cannot run here: a distribution is absent, or one that is pinned has another version."""
    missing = conformance.missing_needs([name for name, *_ in capture["dependencies"]]
                                        + list(conformance.vector_needs(vector)))
    if missing:
        return f"not installed: {', '.join(missing)}"
    for name, version in pinned.items():
        if name in conformance.vector_needs(vector):
            running = importlib.metadata.version(name)
            if running != version:
                return f"{name} {running} is installed, not the pinned {version}"
    return None


def run(conformance, path: Path, pinned: dict[str, str], verified: set[Path]) -> dict:
    """Run one vector file on the installed module of its script."""
    stem = path.stem
    raw = path.read_bytes()
    document = conformance.parse_document(raw, name=path.name)
    capture = document["capture"]
    # Asking after a distribution that is absent imports it; those are accounted for vector by vector.
    present = {**capture, "dependencies": [row for row in capture["dependencies"] if conformance.installed(row[0])]}
    fatal, other = conformance.environment_differences(present)
    check(not fatal, f"{path.name}: {'; '.join(fatal)}")
    # Each script meets its siblings as a new process would, as it does when it is loaded from the flat directory.
    for name in [name for name in sys.modules if name.split(".")[0] == PACKAGE]:
        del sys.modules[name]
    ran, reasons, failed, module = 0, collections.Counter(), [], None
    for vector in document["vectors"]:
        reason = left_out(capture, vector, conformance, pinned)
        if reason:
            reasons[reason] += 1
            continue
        if module is None:
            module = importlib.import_module(f"{PACKAGE}.{stem}")
        try:
            found = conformance.observed_differences(module, vector)
        except Exception as error:  # said under the vector's id, and the rest still run
            found = [f"the vector could not be run: {type(error).__name__}: {error}"]
        ran += 1
        failed += [f"{vector['id']}: {found[0]}"] if found else []
    check_origins(verified)
    return {"sha256": hashlib.sha256(raw).hexdigest(), "total": len(document["vectors"]), "ran": ran,
            "left_out": dict(reasons), "failed": failed, "other": other}


def main(argv: list[str]) -> None:
    inputs = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    environment, checkout = Path(sys.prefix).resolve(), Path(inputs["checkout"]).resolve()
    scripts, pinned = inputs["scripts"], inputs["pinned"]
    check(sys.prefix != sys.base_prefix, "not running in a virtual environment")
    # The interpreter looks for bytecode only under the prefix, where this environment has none yet.
    check(sys.pycache_prefix and not Path(sys.pycache_prefix, *environment.parts[1:]).exists(),
          "stored bytecode could be run instead of the installed files")
    here = Path.cwd().resolve()
    check(not here.is_relative_to(checkout), f"running inside the checkout, in {here}")
    verified = installed_files(environment, inputs["files"])
    spec = importlib.util.find_spec(PACKAGE)
    check(spec and spec.origin and Path(spec.origin).resolve() in verified,
          f"{PACKAGE} would be imported from {spec and spec.origin}")
    check_isolation(checkout, scripts)

    sys.path.insert(0, str(here))
    from tests import _conformance as conformance

    check_isolation(checkout, scripts)
    # A class of the package has the package in its module name; vectors record the flat one.
    flat = {stem: stem for stem in scripts} | conformance.MODULE_ALIASES
    conformance.MODULE_ALIASES.update({f"{PACKAGE}.{name}": alias for name, alias in flat.items()})

    report = {path.stem: run(conformance, path, pinned, verified)
              for path in sorted(conformance.VECTOR_DIR.glob("*.json"))}
    check_public(inputs["public"])
    check_origins(verified)
    for name in scripts:
        check(name not in sys.modules, f"a script was imported by its flat name: {name}")
    Path("report.json").write_text(json.dumps(report), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
