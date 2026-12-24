#!/usr/bin/env python3
"""Qualify the ``evidence-wiki-core`` distribution for CI and for its release.

Usage, from the checkout that is qualified:

    python tools/qualify_core.py identity             # the release tag matches the event commit
    python tools/qualify_core.py gate [--outdir DIR]  # build, inspect, install and use

``identity`` reads RELEASE_TAG, RELEASE_COMMIT and GITHUB_EVENT_NAME and needs only
the standard library. ``gate`` needs the repository's development environment and a
package index. It builds the wheel and the source archive twice, checks their names,
members and metadata, and installs them with pip into new virtual environments, where
``_core_probe.py`` uses them. DIR receives the two archives only after every check
has passed.
"""

from __future__ import annotations

import argparse
import base64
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
# The wheel with each set of extras, and the source archive with the extra that needs the most.
INSTALLATIONS = (("wheel", None), ("wheel", "records"), ("wheel", "snapshots"), ("sdist", "snapshots"))
# What each distribution an extra may install is imported as.
IMPORT_NAMES = {"llm-wiki-engine": "llm_wiki_engine", "pyyaml": "yaml", "tzdata": "tzdata"}


class Refusal(SystemExit):
    """A failed check; the message says which."""

    def __init__(self, problem: str) -> None:
        super().__init__(f"core qualification failed: {problem}")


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


def installation_expectation(root: Path, extra: str | None) -> dict:
    """What an installation with ``extra`` must be, apart from the sample inputs."""
    metadata = project(root)
    requirements = {name: {build_core._distribution_name(specifier) for specifier in specifiers}
                    for name, specifiers in metadata["optional-dependencies"].items()}
    installed = requirements[extra] if extra else set()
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


def install(artifact: Path, extra: str | None, directory: Path) -> Path:
    """Install ``artifact`` into a new environment and return its interpreter.

    pip, never another installer: the packet engine checks the files that were installed.
    """
    run([sys.executable, "-m", "venv", str(directory)], cwd=directory.parent)
    python = directory / "bin" / "python"
    requirement = f"{PROJECT_NAME}{f'[{extra}]' if extra else ''} @ {artifact.as_uri()}"
    run([str(python), "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check", requirement],
        cwd=directory.parent)
    return python


def exercise(python: Path, expectation: dict, scratch: Path) -> None:
    """Run a copy of the probe from a folder outside the checkout."""
    outside = scratch / "outside"
    outside.mkdir(exist_ok=True)
    shutil.copyfile(REPO_ROOT / PROBE, outside / "probe.py")
    (outside / "expectation.json").write_text(json.dumps(expectation), encoding="utf-8", newline="\n")
    run([str(python), "-I", "probe.py", "expectation.json"], cwd=outside)


def gate(root: Path, outdir: Path | None) -> dict[str, str]:
    """Run every check and return the SHA-256 of each archive, keeping them in ``outdir``."""
    if outdir is not None and outdir.exists() and (not outdir.is_dir() or any(outdir.iterdir())):
        raise Refusal(f"{outdir} must be a new or empty directory")
    metadata = project(root)
    with tempfile.TemporaryDirectory(prefix="evidence-wiki-core-qualify-") as directory:
        scratch = Path(directory).resolve()
        if scratch.is_relative_to(root.resolve()):
            raise Refusal("the temporary directory must be outside the repository")
        wheel, sdist = build_twice(root, scratch, metadata["version"])
        check_archives(wheel, sdist, build_core.plan(root), metadata)
        digests = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (wheel, sdist)}
        run([sys.executable, "-m", "twine", "check", "--strict", str(wheel), str(sdist)], cwd=scratch)
        samples = sample_inputs(root)
        for number, (kind, extra) in enumerate(INSTALLATIONS):
            print(f"Installing the {kind}" + (f" with [{extra}]" if extra else ""), flush=True)
            python = install({"wheel": wheel, "sdist": sdist}[kind], extra, scratch / f"environment-{number}")
            exercise(python, installation_expectation(root, extra) | samples, scratch)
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
    commands.add_parser("gate", help="Build, inspect, install and use the distribution.").add_argument(
        "--outdir", type=Path, help="A new or empty directory that receives the archives that passed.")
    args = parser.parse_args(argv)
    try:
        if args.command == "identity":
            version = identity(REPO_ROOT, dict(os.environ))
            print(f"Validated release identity: {PROJECT_NAME} {version}")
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
