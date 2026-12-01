#!/usr/bin/env python3
"""Maintain the retired starter scripts, the digest of every version that shipped, and their fixtures.

A starter script is retired when a version of it shipped under ``workspace-template/scripts/``
and the current template no longer has it. ``evidence-wiki upgrade`` removes a retired script
from a workspace only when the workspace copy is byte-identical to one of those versions.

A version shipped when it was the content of that path in a commit reachable from the selected
ref (``HEAD`` by default) or in a tag. Every blob the path ever held on that history is listed,
not only released ones, because a workspace can be created from any commit of the default branch.

Three files are written, so that the suite can check them without git history:

- ``workspace-template/scripts/_retired_scripts.py``: each retired name and its digests;
- ``tests/fixtures/retired-scripts/shipped-script-names.txt``: every script name that ever
  shipped or ships now;
- ``tests/fixtures/retired-scripts/shipped-versions.tar.xz``: the bytes of every listed
  version, as ``<sha256>/<name>``.

Usage:

    .venv/bin/python tools/sync_retired_scripts.py            # rewrite all three from git history
    .venv/bin/python tools/sync_retired_scripts.py --check    # exit 1 when any of them differs

Both need the complete git history; a shallow clone or a source distribution exits with 2.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import lzma
import subprocess
import sys
import tarfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = "workspace-template/scripts"
OUTPUT = ROOT / SCRIPTS / "_retired_scripts.py"
FIXTURES = ROOT / "tests/fixtures/retired-scripts"
NAMES = FIXTURES / "shipped-script-names.txt"
VERSIONS = FIXTURES / "shipped-versions.tar.xz"
HEADER = '''#!/usr/bin/env python3
"""Starter scripts that no longer ship, and the digest of every version of each that shipped.

``evidence-wiki upgrade`` reads this table as data and never imports it. It removes
``scripts/<name>`` for a listed name only when the file's bytes match one of that name's
digests, and refuses the upgrade when a listed file matches none of them.

Generated from git history by ``tools/sync_retired_scripts.py``; do not edit by hand.
"""

'''
NAMES_HEADER = ("# Every workspace script name that ever shipped under workspace-template/scripts/ or ships now.\n"
                "# Generated from git history by tools/sync_retired_scripts.py; do not edit by hand.\n")


class HistoryUnavailable(RuntimeError):
    """The checkout cannot prove which script versions shipped."""


class CaseCollision(ValueError):
    """A retired name differs from a shipped or another retired name only in case."""


def git(*args: str, data: bytes | None = None) -> bytes:
    try:
        process = subprocess.run(  # noqa: S603
            ["git", "-C", str(ROOT), *args], input=data, capture_output=True, check=False  # noqa: S607
        )
    except OSError as error:
        raise HistoryUnavailable(f"git is not available: {error}") from error
    if process.returncode != 0:
        raise HistoryUnavailable(f"git {args[0]} failed: {process.stderr.decode(errors='replace').strip()}")
    return process.stdout


def require_history(ref: str) -> None:
    try:
        top = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
    except HistoryUnavailable as error:
        raise HistoryUnavailable("not a git checkout") from error
    if top != ROOT.resolve():
        raise HistoryUnavailable(f"{ROOT} is not the top of its own git checkout")
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        raise HistoryUnavailable("the checkout is shallow")
    git("rev-parse", "--verify", "--quiet", ref + "^{commit}")


def _script_name(path: str) -> str | None:
    prefix = SCRIPTS + "/"
    if not path.startswith(prefix):
        return None
    name = path[len(prefix):]
    return name if name.endswith(".py") and "/" not in name else None


def shipped_versions(ref: str = "HEAD") -> dict[str, set[str]]:
    """Return every blob each top-level script name held on ``ref``'s history or in a tag."""
    versions: dict[str, set[str]] = defaultdict(set)
    log = git("log", "--format=", "--raw", "--no-abbrev", "--root", "-m", "--full-history", "--no-renames",
              ref, "--", SCRIPTS + "/")
    for line in log.decode().splitlines():
        if not line.startswith(":"):
            continue
        meta, path = line.split("\t", 1)
        fields = meta.split()
        name, mode, blob = _script_name(path), fields[1], fields[3]
        if name is not None and mode in {"100644", "100755"} and set(blob) != {"0"}:
            versions[name].add(blob)
    for tag in git("tag", "--list").decode().split():
        for line in git("ls-tree", tag, SCRIPTS + "/").decode().splitlines():
            meta, path = line.split("\t", 1)
            mode, kind, blob = meta.split()
            name = _script_name(path)
            if name is not None and kind == "blob" and mode in {"100644", "100755"}:
                versions[name].add(blob)
    return versions


def blob_contents(blobs: list[str]) -> dict[str, bytes]:
    output = git("cat-file", "--batch", data="".join(blob + "\n" for blob in blobs).encode())
    contents: dict[str, bytes] = {}
    offset = 0
    for blob in blobs:
        end = output.index(b"\n", offset)
        oid, kind, size = output[offset:end].decode().split()
        if oid != blob or kind != "blob":
            raise HistoryUnavailable(f"blob {blob} is not readable")
        start = end + 1
        contents[blob] = output[start:start + int(size)]
        offset = start + int(size) + 1
    return contents


def current_names() -> set[str]:
    return {path.name for path in (ROOT / SCRIPTS).glob("*.py")}


def retired_names(shipped: set[str], current: set[str]) -> list[str]:
    """Shipped names the template no longer has; a name that differs from another only in case is refused.

    On a case-insensitive file system such a name is the same file as the shipped script, so the
    upgrade would remove a live script. A case-only rename needs its own migration.
    """
    folded_current = {name.casefold() for name in current}
    retired = sorted(shipped - current)
    folded: dict[str, str] = {}
    for name in retired:
        if name.casefold() in folded_current:
            raise CaseCollision(f"{name} differs from a shipped script only in case")
        if name.casefold() in folded:
            raise CaseCollision(f"{name} and {folded[name.casefold()]} differ only in case")
        folded[name.casefold()] = name
    return retired


def derive(ref: str = "HEAD") -> tuple[dict[str, tuple[str, ...]], set[str], dict[tuple[str, str], bytes]]:
    """Return the retired table, every shipped name, and each retired version's bytes by (digest, name)."""
    require_history(ref)
    versions = shipped_versions(ref)
    current = current_names()
    retired = retired_names(set(versions), current)
    contents = blob_contents(sorted({blob for name in retired for blob in versions[name]}))
    files = {}
    for name in retired:
        for blob in versions[name]:
            files[("sha256:" + hashlib.sha256(contents[blob]).hexdigest(), name)] = contents[blob]
    table = {name: tuple(sorted(value for value, owner in files if owner == name)) for name in retired}
    return table, set(versions) | current, files


def expected_table(ref: str = "HEAD") -> dict[str, tuple[str, ...]]:
    return derive(ref)[0]


def render(table: dict[str, tuple[str, ...]]) -> bytes:
    lines = [HEADER.rstrip("\n"), "", "RETIRED_SCRIPTS = {"]
    for name in sorted(table):
        lines.append(f'    "{name}": (')
        lines.extend(f'        "{value}",' for value in table[name])
        lines.append("    ),")
    lines.append("}")
    return ("\n".join(lines) + "\n").encode()


def render_names(names: set[str]) -> bytes:
    return (NAMES_HEADER + "".join(name + "\n" for name in sorted(names))).encode()


def read_names(raw: bytes) -> set[str]:
    return {line for line in raw.decode("utf-8").splitlines() if line and not line.startswith("#")}


def render_versions(files: dict[tuple[str, str], bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz", format=tarfile.PAX_FORMAT,
                      preset=9 | lzma.PRESET_EXTREME) as archive:
        for (value, name), data in sorted(files.items()):
            info = tarfile.TarInfo(f"{value.removeprefix('sha256:')}/{name}")
            info.size, info.mode, info.mtime = len(data), 0o644, 0
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def read_versions(raw: bytes) -> dict[tuple[str, str], bytes]:
    """Each archived version by ``(sha256:<digest>, name)``; anything but plain members is refused."""
    files: dict[tuple[str, str], bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:xz") as archive:
        for member in archive.getmembers():
            directory, _, name = member.name.partition("/")
            if not member.isfile() or not name or "/" in name or (f"sha256:{directory}", name) in files:
                raise ValueError(f"unexpected archive member {member.name!r}")
            files[(f"sha256:{directory}", name)] = archive.extractfile(member).read()
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Derive the retired starter scripts from git history.")
    parser.add_argument("--check", action="store_true", help="Report a difference and exit 1; write nothing.")
    parser.add_argument("--ref", default="HEAD", help="History to read in addition to every tag (default HEAD).")
    args = parser.parse_args(argv)
    try:
        table, names, files = derive(args.ref)
    except HistoryUnavailable as error:
        print(f"Cannot derive retired scripts: {error}.", file=sys.stderr)
        return 2
    except CaseCollision as error:
        print(f"Cannot retire scripts automatically: {error}.", file=sys.stderr)
        return 1
    outputs = {OUTPUT: render(table), NAMES: render_names(names)}
    if args.check:
        stale = [path for path, raw in outputs.items()
                 if not path.is_file() or path.is_symlink() or path.read_bytes() != raw]
        if not VERSIONS.is_file() or VERSIONS.is_symlink() or read_versions(VERSIONS.read_bytes()) != files:
            stale.append(VERSIONS)
        if stale:
            for path in stale:
                print(f"{path.relative_to(ROOT)} differs from git history.")
            print("Run: tools/sync_retired_scripts.py")
            return 1
        print("Retired starter scripts match git history.")
        return 0
    outputs[VERSIONS] = render_versions(files)
    for path, raw in outputs.items():
        if path.is_symlink():
            print(f"{path.relative_to(ROOT)} must not be a symbolic link.", file=sys.stderr)
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        print(f"Wrote {path.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
