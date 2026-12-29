#!/usr/bin/env python3
"""Qualify the ``evidence-wiki-core`` distribution for CI and for its release.

Usage, from the checkout that is qualified:

    python tools/qualify_core.py identity             # the release tag matches the event commit
    python tools/qualify_core.py history              # no outcome that main ever recorded is lost
    python tools/qualify_core.py gate [--outdir DIR]  # build, inspect, install and use

``identity`` reads RELEASE_TAG, RELEASE_COMMIT and GITHUB_EVENT_NAME. It and ``history``
need the full git history with ``origin/main`` and only the standard library. ``gate``
needs the repository's development environment and a package index. It builds the wheel
and the source archive twice, checks their names, members and metadata, and installs
them with pip into new virtual environments, where ``_core_probe.py`` uses them and
``_core_vectors.py`` runs the conformance vectors on the installed modules. DIR receives
the two archives only after every check has passed.
"""

from __future__ import annotations

import argparse
import base64
import collections
import email.parser
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import build_core  # noqa: E402
from tools._installation_contract import (  # noqa: E402
    admitted_archive,
    archive_bytes,
    check_archive_directories,
    check_metadata,
    check_wheel_installation,
)

PROJECT_NAME = "evidence-wiki-core"
TAG_PREFIX = "core-v"
CHANGELOG = f"{build_core.DISTRIBUTION}/CHANGELOG.md"
PROBE = "tools/_core_probe.py"
RUNNER = "tools/_core_vectors.py"
# What the runner imports from the repository; with the vector files, all that is copied beside it.
HARNESS = ("tests/__init__.py", "tests/_conformance.py", "tests/_script_loader.py")
VECTORS = "tests/fixtures/core-conformance"
# The README section that names each shipped script without a vector file, one in each table row.
RECORDED_HEADING = "## Recorded outcomes"
# The extra that must be able to run every vector.
COMPLETE_EXTRA = "snapshots"
# The wheel with each set of extras, the source archive with the extra that needs the most, and the
# wheel as a project meets it that has a newer packet engine than the pinned one of its own.
INSTALLATIONS = (("wheel", None, None), ("wheel", "records", None), ("wheel", "snapshots", None),
                 ("sdist", "snapshots", None), ("wheel", "records", f"{build_core.ENGINE_DISTRIBUTION}==6.4.0"))
# How many installations are made and used at once.
PARALLEL = 3
# What each distribution an extra may install is imported as.
IMPORT_NAMES = {"llm-wiki-engine": "llm_wiki_engine", "pyyaml": "yaml", "tzdata": "tzdata"}


class Refusal(SystemExit):
    """A failed check; the message says which."""

    def __init__(self, problem: str) -> None:
        super().__init__(f"core qualification failed: {problem}")
        self.problem = problem


def project(root: Path) -> dict:
    return tomllib.loads((root / build_core.DISTRIBUTION / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def identity(root: Path, environment: dict[str, str]) -> str:
    """Check the release tag, version and changelog of the event commit; return the version.

    A manual run is a rehearsal: it may omit the tag and may run on a commit that is not
    yet on ``main``. Every other run is a publication and may do neither.
    """
    rehearsal = environment.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    commit = environment.get("RELEASE_COMMIT", "")
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], encoding="utf-8")  # noqa: S603, S607
    if head.strip() != commit:
        raise Refusal("the checkout does not match the release event commit")
    metadata = project(root)
    version = metadata["version"]
    expected = f"{TAG_PREFIX}{version}"
    tag = environment.get("RELEASE_TAG", "")
    if not tag:
        if not rehearsal:
            raise Refusal("publication must supply its release tag")
        tag = expected
    if metadata["name"] != PROJECT_NAME:
        raise Refusal(f"unexpected project name: {metadata['name']!r}")
    if tag != expected:
        raise Refusal(f"release tag {tag!r} must equal {expected!r}")
    heading = re.compile(rf"^## {re.escape(version)} - \d{{4}}-\d{{2}}-\d{{2}}$", re.MULTILINE)
    if heading.search((root / CHANGELOG).read_text(encoding="utf-8")) is None:
        raise Refusal(f"{CHANGELOG} has no dated heading for {version}")
    if not rehearsal:
        # Exit 1 means not an ancestor; a missing ref or a shallow history fails too, so both refuse.
        ancestor = subprocess.run(  # noqa: S603
            ["git", "-C", str(root), "merge-base", "--is-ancestor", commit, "refs/remotes/origin/main"],  # noqa: S607
            check=False)
        if ancestor.returncode != 0:
            raise Refusal(f"release commit {commit} is not on main")
    return version


def history(root: Path) -> dict[str, int]:
    """Require every outcome that main ever recorded, or the ledger entry for its replacement.

    A vector file says itself how many vectors it has, so one that lost some looks whole to ``gate``. What
    main held before is what no later change can rewrite: each line of each version of a file is still in
    that file, or the file's ledger holds its hash. The versions are those along main's first parents that
    the commit contains, so a commit that is not on main answers for what main had where it left main.
    Returns how many outcomes each of main's files has now.
    """
    from tests import _conformance as conformance

    def git(*arguments: str) -> str:
        return subprocess.check_output(["git", "-C", str(root), *arguments], encoding="utf-8")  # noqa: S603, S607

    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        raise Refusal("the checkout is shallow; the recorded outcomes are compared with all of main's history")
    contained = set(git("rev-list", "HEAD").split())
    versions = collections.defaultdict(set)
    for commit in git("rev-list", "--first-parent", "refs/remotes/origin/main", "--", VECTORS).split():
        for row in git("ls-tree", commit, f"{VECTORS}/").splitlines() if commit in contained else ():
            fields, _, name = row.partition("\t")
            if name.endswith(".json"):
                versions[name].add(fields.split()[2])
    if not versions:
        raise Refusal(f"main has no version of {VECTORS} to compare the recorded outcomes with")
    counts, problems = {}, []
    for name, blobs in sorted(versions.items()):
        lines, noted, lost = set(), set(), set()
        try:
            if (root / name).is_file():
                raw = (root / name).read_bytes()
                lines.update(conformance.section_lines(raw, "vectors"))
                noted.update((entry["id"], entry["previous_sha256"]) for entry in conformance.ledger_of(raw))
        except ValueError as error:
            problems.append(f"{name} cannot be read: {error}")
            continue
        for blob in blobs:
            for line in conformance.section_lines(git("cat-file", "blob", blob).encode("utf-8"), "vectors"):
                if line not in lines and (key := (json.loads(line)["id"], conformance.line_sha256(line))) not in noted:
                    lost.add(key[0])
        if lost:
            problems.append(f"{name}: neither in the file nor in its ledger: {len(lost)}, the first {min(lost)}")
        counts[name] = len(lines)
    if problems:
        raise Refusal("outcomes that main recorded are lost; put them back as main had them:\n  "
                      + "\n  ".join(problems))
    return counts


def run(argv: list[str], *, cwd: Path) -> None:
    completed = subprocess.run(argv, cwd=cwd, check=False)  # noqa: S603 -- this tool's own interpreters and arguments.
    if completed.returncode != 0:
        raise Refusal(f"{' '.join(argv)} exited with {completed.returncode}")


def artifact_names(version: str) -> tuple[str, str]:
    return f"evidence_wiki_core-{version}-py3-none-any.whl", f"evidence_wiki_core-{version}.tar.gz"


def build_twice(root: Path, scratch: Path, version: str) -> tuple[Path, Path]:
    """Build both archives twice from separate plans and require the same names and bytes."""
    first, second = scratch / "first", scratch / "second"
    for directory in (first, second):
        build_core.build(build_core.plan(root), directory, root)
    check_identical(first, second, artifact_names(version))
    wheel, sdist = artifact_names(version)
    return first / wheel, first / sdist


def check_identical(first: Path, second: Path, names: tuple[str, str]) -> None:
    for directory in (first, second):
        found = sorted(path.name for path in directory.iterdir())
        if found != sorted(names):
            raise Refusal(f"the build wrote {found}, expected {sorted(names)}")
    for name in names:
        if (first / name).read_bytes() != (second / name).read_bytes():
            raise Refusal(f"{name} differs between two builds of the same source")


def check_members(kind: str, values: dict[str, bytes], sources: dict[str, bytes], generated: set[str]) -> None:
    missing, extra = sorted((set(sources) | generated) - set(values)), sorted(set(values) - set(sources) - generated)
    if missing or extra:
        raise Refusal(f"the {kind} has the wrong members; missing: {missing[:8]}, unexpected: {extra[:8]}")
    changed = sorted(name for name, content in sources.items() if values[name] != content)
    if changed:
        raise Refusal(f"the {kind} holds other bytes than the build tree: {changed[:8]}")


def check_archives(wheel: Path, sdist: Path, tree: dict[str, bytes], metadata: dict) -> None:
    """Require the archives to hold the build tree and to declare what the pyproject declares."""
    version = metadata["version"]
    if (wheel.name, sdist.name) != artifact_names(version):
        raise Refusal(f"unexpected archive names: {wheel.name}, {sdist.name}")
    info = f"evidence_wiki_core-{version}.dist-info/"
    extras = metadata["optional-dependencies"]
    declared = {"name": PROJECT_NAME, "version": version, "requires_python": metadata["requires-python"],
                "dependencies": metadata.get("dependencies", []), "optional_dependencies": extras}
    try:
        roots = {name.split("/", 1)[0] for name in admitted_archive(sdist, "sdist")}
        if roots != {f"evidence_wiki_core-{version}"}:
            raise Refusal(f"unexpected source archive root: {sorted(roots)}")
        wheel_values, sdist_values = archive_bytes(wheel, "wheel"), archive_bytes(sdist, "sdist")
        packaged = {path: content for path, content in tree.items() if path.startswith(f"{build_core.PACKAGE}/")}
        check_members("wheel", wheel_values, packaged | {info + "licenses/LICENSE": tree["LICENSE"]},
                      {info + name for name in ("METADATA", "WHEEL", "RECORD")})
        check_members("source archive", sdist_values, tree, {"PKG-INFO"})
        check_archive_directories(wheel, "wheel", wheel_values)
        check_archive_directories(sdist, "sdist", sdist_values)
        for data in (wheel_values[info + "METADATA"], sdist_values["PKG-INFO"]):
            check_metadata(data, declared)
            provided = sorted(email.parser.BytesParser().parsebytes(data).get_all("Provides-Extra", []))
            if provided != sorted(extras):
                raise Refusal(f"the archives provide the extras {provided}, expected {sorted(extras)}")
            # The description, which PyPI shows, follows the first blank line.
            if data.partition(b"\n\n")[2] != tree["README.md"]:
                raise Refusal("the archive metadata does not carry the README of the build tree")
        check_wheel_installation(wheel_values, info)
    except (ValueError, OSError, EOFError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise Refusal(f"an archive cannot be accepted: {error}") from error


def requirements_of(metadata: dict) -> dict[str, dict[str, str]]:
    """For each extra, the distributions it installs and the specifier of each."""
    return {name: {build_core._distribution_name(specifier): specifier for specifier in specifiers}
            for name, specifiers in metadata["optional-dependencies"].items()}


def installed_by(metadata: dict, extra: str | None, beside: str | None) -> dict[str, str]:
    """What an installation holds besides the package: each distribution and the specifier that decides it."""
    installed = dict(requirements_of(metadata)[extra]) if extra else {}
    if beside:
        installed[build_core._distribution_name(beside)] = beside
    return installed


def installation_expectation(root: Path, extra: str | None, beside: str | None = None) -> dict:
    """What an installation with ``extra``, and ``beside`` installed with it, must be, apart from the sample inputs."""
    metadata = project(root)
    requirements = {name: set(specifiers) for name, specifiers in requirements_of(metadata).items()}
    installed = set(installed_by(metadata, extra, beside))
    modules = {name: module["extra"] for name, module in build_core.load_map(root)["modules"].items()}
    # The function that ``evidence_wiki.contract()`` calls on the installed scripts.
    digest = runpy.run_path(str(root / "src/evidence_wiki/_core_source.py"))["installed_source_digest"]
    return {"checkout": str(root), "version": metadata["version"], "source_digest": digest(root / build_core.SCRIPTS),
            "present": sorted(IMPORT_NAMES[distribution] for distribution in installed), "modules": modules,
            "covered": sorted(name for name, needed in modules.items()
                              if needed is None or requirements[needed] <= installed)}


def sample_inputs(root: Path) -> dict:
    """Inputs the probe cannot write itself: a signed snapshot, a market delivery and a context packet."""
    from tests._market_fixture import SOURCE_ID, example
    from tests._packet_inputs import packet

    cases = runpy.run_path(str(root / "tests/fixtures/core-conformance/_snapshot_verifier.cases.py"))
    snapshot = cases["bundle_of"](1)
    encoded = lambda data: base64.b64encode(data).decode("ascii")  # noqa: E731
    return {"snapshot": encoded(snapshot), "trust": encoded(cases["trust_for"](snapshot)),
            "market": {"source_id": SOURCE_ID, "files": {path: encoded(data) for path, data in example()[0].items()}},
            "packet": encoded(packet("v1-json-without-knowledge"))}


def install(artifact: Path, extra: str | None, directory: Path, beside: str | None = None) -> Path:
    """Install ``artifact`` into a new environment and return its interpreter.

    pip, never another installer: the packet engine checks the files that were installed.
    """
    run([sys.executable, "-m", "venv", str(directory)], cwd=directory.parent)
    python = directory / "bin" / "python"
    requirement = f"{PROJECT_NAME}{f'[{extra}]' if extra else ''} @ {artifact.as_uri()}"
    run([str(python), "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check", requirement,
         *([beside] if beside else [])], cwd=directory.parent)
    return python


def exercise(python: Path, expectation: dict, scratch: Path) -> None:
    """Run a copy of the probe from a folder outside the checkout."""
    outside = scratch / "outside"
    outside.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_ROOT / PROBE, outside / "probe.py")
    (outside / "expectation.json").write_text(json.dumps(expectation), encoding="utf-8", newline="\n")
    run([str(python), "-I", "probe.py", "expectation.json"], cwd=outside)


def vector_files(root: Path, scripts: list[str]) -> dict[str, Path]:
    """The vector file of each shipped script that has one."""
    found = {stem: root / VECTORS / f"{stem}.json" for stem in scripts}
    return {stem: path for stem, path in found.items() if path.is_file()}


def check_unfrozen(root: Path, scripts: list[str]) -> None:
    """Require the README to name exactly the shipped scripts that no vector file covers.

    The section must also name each hand-written module of the package: no vector file can cover one.
    """
    readme = (root / build_core.DISTRIBUTION / "README.md").read_text(encoding="utf-8")
    section = re.search(rf"^{RECORDED_HEADING}\n(.*?)(?=^## |\Z)", readme, re.MULTILINE | re.DOTALL)
    named = set(re.findall(r"^\| `(_\w+)` \|", section[1] if section else "", re.MULTILINE))
    unfrozen = set(scripts) - set(vector_files(root, scripts))
    if named != unfrozen:
        raise Refusal(f"{build_core.DISTRIBUTION}/README.md, {RECORDED_HEADING!r}, must name the shipped scripts "
                      f"without a vector file; missing: {sorted(unfrozen - named)}, "
                      f"named but not so: {sorted(named - unfrozen)}")
    handwritten = sorted(path.name for path in (root / build_core.PACKAGE_FILES).glob("*.py"))
    unnamed = [name for name in handwritten if f"`{name}`" not in section[1]] if section else handwritten
    if unnamed:
        raise Refusal(f"{build_core.DISTRIBUTION}/README.md, {RECORDED_HEADING!r}, must name the hand-written "
                      f"modules of the package: {unnamed}")


def pinned_versions(metadata: dict) -> dict[str, str]:
    """The version of the packet engine that the package pins; with any other, a vector that needs it cannot run."""
    return {name: specifier.partition("==")[2] for specifiers in requirements_of(metadata).values()
            for name, specifier in specifiers.items() if name == build_core.ENGINE_DISTRIBUTION}


def built_expectation(root: Path, covered: list[str], tree: dict[str, bytes]) -> dict:
    """What the runner holds an installation to: the files of the build tree and the names of the ``covered`` modules."""
    modules = build_core.load_map(root)["modules"]
    return {"files": {path: hashlib.sha256(content).hexdigest() for path, content in tree.items()
                      if path.startswith(f"{build_core.PACKAGE}/")},
            "public": {name: modules[name]["names"] for name in covered}}


def run_vectors(python: Path, root: Path, folder: Path, built: dict) -> dict:
    """Run a copy of the vector runner, the harness and the vector files from a folder outside the checkout."""
    scripts = build_core.load_map(root)["scripts"]
    (folder / "tests").mkdir(parents=True)
    (folder / VECTORS).mkdir(parents=True)
    shutil.copyfile(REPO_ROOT / RUNNER, folder / "run_vectors.py")
    for name in HARNESS:
        shutil.copyfile(REPO_ROOT / name, folder / name)
    for path in vector_files(root, scripts).values():
        shutil.copyfile(path, folder / VECTORS / path.name)
    inputs = {"checkout": str(root), "scripts": scripts, "pinned": pinned_versions(project(root))} | built
    (folder / "expectation.json").write_text(json.dumps(inputs), encoding="utf-8", newline="\n")
    run([str(python), "-I", "-X", f"pycache_prefix={folder / 'bytecode'}", "run_vectors.py", "expectation.json"],
        cwd=folder)
    report = folder / "report.json"
    if not report.is_file():
        raise Refusal("the vector runner ended without a report")
    return json.loads(report.read_text(encoding="utf-8"))


def vector_expectation(root: Path, extra: str | None, beside: str | None) -> dict:
    """What an installation must run of each vector file and what it may leave out, from the files themselves."""
    metadata = project(root)
    installed = installed_by(metadata, extra, beside)
    engine = installed.get(build_core.ENGINE_DISTRIBUTION, "").partition("==")[2]
    pinned = pinned_versions(metadata)
    expected = {}
    for stem, path in vector_files(root, build_core.load_map(root)["scripts"]).items():
        raw = path.read_bytes()
        document = json.loads(raw)
        capture = document["capture"]
        reasons = collections.Counter()
        for vector in document["vectors"]:
            needs = vector.get("needs", [])
            missing = [name for name in [name for name, *_ in capture["dependencies"]] + needs
                       if build_core._distribution_name(name) not in installed]
            if missing:
                reasons[f"not installed: {', '.join(missing)}"] += 1
            elif build_core.ENGINE_DISTRIBUTION in needs and engine != pinned[build_core.ENGINE_DISTRIBUTION]:
                reasons[f"{build_core.ENGINE_DISTRIBUTION} {engine} is installed, not the pinned "
                        f"{pinned[build_core.ENGINE_DISTRIBUTION]}"] += 1
        # Whether the file's own distributions are here: without them the script may run nothing at all.
        there = all(build_core._distribution_name(name) in installed for name, *_ in capture["dependencies"])
        expected[stem] = {"sha256": hashlib.sha256(raw).hexdigest(), "total": len(document["vectors"]),
                          "ran": len(document["vectors"]) - sum(reasons.values()), "left_out": dict(reasons),
                          "there": there}
    return expected


def check_vectors(expected: dict, report: dict, complete: bool) -> list[str]:
    """What keeps a report of the runner from being the whole of the vectors, each with its recorded outcome."""
    problems = []
    if sorted(report) != sorted(expected):
        problems.append(f"the vector files run are not the checkout's; not run: {sorted(set(expected) - set(report))}, "
                        f"unknown: {sorted(set(report) - set(expected))}")
    for stem in sorted(set(report) & set(expected)):
        found, wanted = report[stem], expected[stem]
        if (found["sha256"], found["total"]) != (wanted["sha256"], wanted["total"]):
            problems.append(f"{stem}: the vector file run is not the checkout's")
        if found["failed"]:
            captured = "".join(f"; {difference}" for difference in found["other"])
            problems.append(f"{stem}: {len(found['failed'])} vectors differ, the first: {found['failed'][0]}{captured}")
        if found["ran"] + sum(found["left_out"].values()) != found["total"]:
            problems.append(f"{stem}: {found['ran']} run and {sum(found['left_out'].values())} left out are not "
                            f"{found['total']}")
        if wanted["there"] and not found["ran"]:
            problems.append(f"{stem}: nothing ran, although its dependencies are installed")
        if (found["ran"], found["left_out"]) != (wanted["ran"], wanted["left_out"]):
            problems.append(f"{stem}: ran {found['ran']} and left out {found['left_out']}, expected "
                            f"{wanted['ran']} and {wanted['left_out']}")
        if complete and found["left_out"]:
            problems.append(f"{stem}: this installation must run every vector, but left out {found['left_out']}")
    return problems


def vector_lines(report: dict) -> list[str]:
    """One line for each script: how many vectors ran, and how many were left out and why."""
    lines = []
    for stem, found in sorted(report.items()):
        left = "".join(f", {count} left out ({reason})" for reason, count in sorted(found["left_out"].items()))
        other = "".join(f"; {difference}" for difference in found["other"])
        failed = f", {len(found['failed'])} differ, the first: {found['failed'][0]}" if found["failed"] else ""
        lines.append(f"  {stem}: {found['ran']} of {found['total']} ran{left}{failed}{other}")
    return lines


def title(kind: str, extra: str | None, beside: str | None) -> str:
    return f"the {kind}" + (f" with [{extra}]" if extra else "") + (f" and {beside} beside it" if beside else "")


def gate(root: Path, outdir: Path | None) -> dict[str, str]:
    """Run every check and return the SHA-256 of each archive, keeping them in ``outdir``."""
    if outdir is not None and outdir.exists() and (not outdir.is_dir() or any(outdir.iterdir())):
        raise Refusal(f"{outdir} must be a new or empty directory")
    metadata = project(root)
    check_unfrozen(root, build_core.load_map(root)["scripts"])
    with tempfile.TemporaryDirectory(prefix="evidence-wiki-core-qualify-") as directory:
        scratch = Path(directory).resolve()
        if scratch.is_relative_to(root.resolve()):
            raise Refusal("the temporary directory must be outside the repository")
        wheel, sdist = build_twice(root, scratch, metadata["version"])
        tree = build_core.plan(root)
        check_archives(wheel, sdist, tree, metadata)
        digests = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (wheel, sdist)}
        run([sys.executable, "-m", "twine", "check", "--strict", str(wheel), str(sdist)], cwd=scratch)
        samples = sample_inputs(root)

        # All of this before the threads start: the source digest is computed with runpy, which is not thread-safe.
        expected = []
        for _, extra, beside in INSTALLATIONS:
            installation = installation_expectation(root, extra, beside)
            expected.append((installation | samples, built_expectation(root, installation["covered"], tree),
                             vector_expectation(root, extra, beside)))

        def qualify(number: int, kind: str, extra: str | None, beside: str | None) -> dict:
            print(f"Installing {title(kind, extra, beside)}", flush=True)
            python = install({"wheel": wheel, "sdist": sdist}[kind], extra, scratch / f"environment-{number}", beside)
            use = scratch / f"use-{number}"
            exercise(python, expected[number][0], use)
            return run_vectors(python, root, use / "vectors", expected[number][1])

        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            futures = [pool.submit(qualify, number, *installation)
                       for number, installation in enumerate(INSTALLATIONS)]
        problems = []
        for (kind, extra, beside), (_, _, vectors), future in zip(INSTALLATIONS, expected, futures, strict=True):
            name = title(kind, extra, beside)
            try:
                report = future.result()
            except (Exception, Refusal) as error:  # said with the others, so that one failure hides none
                problems.append(f"{name}: {getattr(error, 'problem', None) or f'{type(error).__name__}: {error}'}")
                continue
            print(f"Vectors run on {name}:", *vector_lines(report), sep="\n", flush=True)
            problems += [f"{name}: {problem}" for problem in check_vectors(vectors, report, extra == COMPLETE_EXTRA)]
        if problems:
            raise Refusal("the installations do not pass:\n  " + "\n  ".join(problems))
        if any(hashlib.sha256((wheel.parent / name).read_bytes()).hexdigest() != digest
               for name, digest in digests.items()):
            raise Refusal("an archive changed while it was qualified")
        if outdir is not None:
            outdir.mkdir(parents=True, exist_ok=True)
            for path in (wheel, sdist):
                shutil.copyfile(path, outdir / path.name)
    return digests


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Qualify the evidence-wiki-core distribution.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("identity", help="Check the release tag, version and changelog of the event commit.")
    commands.add_parser("history", help="Check that no outcome that main ever recorded is lost.")
    commands.add_parser("gate", help="Build, inspect, install and use the distribution.").add_argument(
        "--outdir", type=Path, help="A new or empty directory that receives the archives that passed.")
    args = parser.parse_args(argv)
    try:
        if args.command == "identity":
            version = identity(REPO_ROOT, dict(os.environ))
            print(f"Validated release identity: {PROJECT_NAME} {version}")
        elif args.command == "history":
            counts = history(REPO_ROOT)
            print(f"{sum(counts.values())} recorded outcomes in {len(counts)} files; none that main had is lost")
        else:
            for name, digest in gate(REPO_ROOT, args.outdir).items():
                print(f"{digest}  {name}")
    except build_core.Refusal as refusal:
        raise Refusal(f"the distribution cannot be built: {refusal}") from refusal
    except subprocess.CalledProcessError as error:
        raise Refusal(f"{error.cmd} exited with {error.returncode}") from error
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
