#!/usr/bin/env python3
"""Maintain the list of retired starter scripts and the digest of every version that shipped.

A starter script is retired when a version of it shipped under ``workspace-template/scripts/``
and the current template no longer has it. ``evidence-wiki upgrade`` removes a retired script
from a workspace only when the workspace copy is byte-identical to one of those versions.

A version shipped when it was the content of that path in a commit reachable from the selected
ref (``HEAD`` by default) or in a tag. Every blob the path ever held on that history is listed,
not only released ones, because a workspace can be created from any commit of the default branch.

Usage:

    .venv/bin/python tools/sync_retired_scripts.py            # rewrite the list from git history
    .venv/bin/python tools/sync_retired_scripts.py --check    # exit 1 when the list differs

Both need the complete git history; a shallow clone or a source distribution exits with 2.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = "workspace-template/scripts"
OUTPUT = ROOT / SCRIPTS / "_retired_scripts.py"
HEADER = '''#!/usr/bin/env python3
"""Starter scripts that no longer ship, and the digest of every version of each that shipped.

``evidence-wiki upgrade`` reads this table as data and never imports it. It removes
``scripts/<name>`` for a listed name only when the file's bytes match one of that name's
digests, and refuses the upgrade when a listed file matches none of them.

Generated from git history by ``tools/sync_retired_scripts.py``; do not edit by hand.
"""

'''


class HistoryUnavailable(RuntimeError):
    """The checkout cannot prove which script versions shipped."""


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


def expected_table(ref: str = "HEAD") -> dict[str, tuple[str, ...]]:
    require_history(ref)
    versions = shipped_versions(ref)
    current = {path.name for path in (ROOT / SCRIPTS).glob("*.py")}
    retired = sorted(set(versions) - current)
    contents = blob_contents(sorted({blob for name in retired for blob in versions[name]}))
    return {
        name: tuple(sorted({"sha256:" + hashlib.sha256(contents[blob]).hexdigest() for blob in versions[name]}))
        for name in retired
    }


def render(table: dict[str, tuple[str, ...]]) -> bytes:
    lines = [HEADER.rstrip("\n"), "", "RETIRED_SCRIPTS = {"]
    for name in sorted(table):
        lines.append(f'    "{name}": (')
        lines.extend(f'        "{value}",' for value in table[name])
        lines.append("    ),")
    lines.append("}")
    return ("\n".join(lines) + "\n").encode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Derive the retired starter scripts from git history.")
    parser.add_argument("--check", action="store_true", help="Report a difference and exit 1; write nothing.")
    parser.add_argument("--ref", default="HEAD", help="History to read in addition to every tag (default HEAD).")
    args = parser.parse_args(argv)
    try:
        expected = render(expected_table(args.ref))
    except HistoryUnavailable as error:
        print(f"Cannot derive retired scripts: {error}.", file=sys.stderr)
        return 2
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.is_symlink() or OUTPUT.read_bytes() != expected:
            print(f"{OUTPUT.relative_to(ROOT)} differs from git history. Run: tools/sync_retired_scripts.py")
            return 1
        print("Retired starter scripts match git history.")
        return 0
    if OUTPUT.is_symlink():
        print("The retired script list must not be a symbolic link.", file=sys.stderr)
        return 1
    OUTPUT.write_bytes(expected)
    print(f"Wrote {OUTPUT.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
