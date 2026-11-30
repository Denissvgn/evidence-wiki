"""Real copies of the installed `llm-wiki-engine` package, for checking which code the pinned validator binds.

A copy lives in its own directory, laid out like a site directory: the package, and optionally the
distribution's `.dist-info` with a RECORD recomputed from the copied bytes. Putting that directory
first on `sys.path`, after removing the already imported engine modules, is what a fresh interpreter
with the copy earlier on its import path would see.
"""

from __future__ import annotations

import atexit
import base64
import contextlib
import csv
import functools
import hashlib
import importlib
import importlib.metadata
import io
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

PACKAGE = "llm_wiki_engine"
DISTRIBUTION = "llm-wiki-engine"
PINNED = "6.2.0"


def engine_modules() -> list[str]:
    return [name for name in sys.modules if name == PACKAGE or name.startswith(PACKAGE + ".")]


def copy_engine(site: Path, *, records: bool = True, version: str = PINNED) -> Path:
    """Copy the installed package into `site`; with `records`, also its distribution metadata at `version`."""
    distribution = importlib.metadata.distribution(DISTRIBUTION)
    site.mkdir(parents=True, exist_ok=True)
    shutil.copytree(Path(distribution.locate_file(PACKAGE)), site / PACKAGE, ignore=shutil.ignore_patterns("__pycache__"))
    if records:
        source = Path(distribution.locate_file(f"{PACKAGE}-{distribution.version}.dist-info"))
        target = site / f"{PACKAGE}-{version}.dist-info"
        shutil.copytree(source, target)
        metadata = target / "METADATA"
        metadata.write_text(re.sub(r"(?m)^Version: .*$", f"Version: {version}", metadata.read_text(encoding="utf-8"), count=1),
                            encoding="utf-8")
        rewrite_record(site)
    return site


def rewrite_record(site: Path) -> None:
    """Record the copy's current bytes, as an installer would have for these files."""
    (info,) = site.glob(f"{PACKAGE}-*.dist-info")
    rows = []
    for path, digest, size in csv.reader((info / "RECORD").read_text(encoding="utf-8").splitlines()):
        if ".dist-info/" in path:
            path = info.name + "/" + path.split("/", 1)[1]
        if digest and (site / path).is_file() and path != info.name + "/RECORD":
            data = (site / path).read_bytes()
            encoded = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            digest, size = "sha256=" + encoded, str(len(data))
        rows.append([path, digest, size])
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    (info / "RECORD").write_text(buffer.getvalue(), encoding="utf-8")


def change_one_byte(path: Path) -> None:
    """Replace the final newline with a space: one byte differs and the module still imports."""
    data = path.read_bytes()
    assert data.endswith(b"\n")
    path.write_bytes(data[:-1] + b" ")


def edit_record(site: Path, edit) -> None:
    """Rewrite each package row of the copy's RECORD as `edit(path, digest, size)` returns it."""
    (info,) = site.glob(f"{PACKAGE}-*.dist-info")
    rows = []
    for path, digest, size in csv.reader((info / "RECORD").read_text(encoding="utf-8").splitlines()):
        rows.append(list(edit(path, digest, size)) if path.startswith(PACKAGE + "/") else [path, digest, size])
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    (info / "RECORD").write_text(buffer.getvalue(), encoding="utf-8")


def linked_site(directory: Path, layout: str) -> Path:
    """A recorded copy reached through symbolic links: per file, for the package directory, or for the site."""
    store = copy_engine(directory / "store")
    if layout == "site-directory":
        (directory / "site").symlink_to(store, target_is_directory=True)
        return directory / "site"
    site = directory / "site"
    site.mkdir()
    (info,) = store.glob(f"{PACKAGE}-*.dist-info")
    shutil.copytree(info, site / info.name)
    if layout == "package-directory":
        (site / PACKAGE).symlink_to(store / PACKAGE, target_is_directory=True)
        return site
    assert layout == "per-file"
    (site / PACKAGE).mkdir()
    for source in sorted((store / PACKAGE).iterdir()):
        assert source.is_file()
        (site / PACKAGE / source.name).symlink_to(source)
    return site


def zipped_site(directory: Path) -> Path:
    """The recorded copy as one zip archive, importable from `sys.path` but not made of ordinary files."""
    store = copy_engine(directory / "store")
    archive = directory / "site.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in sorted(store.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(store).as_posix())
    return archive


@functools.cache
def shadow_site() -> Path:
    """A changed copy of the package with no distribution records of its own, built once per process."""
    site = Path(tempfile.mkdtemp(prefix="engine-shadow-"))
    atexit.register(shutil.rmtree, site, True)
    copy_engine(site, records=False)
    change_one_byte(site / PACKAGE / "context_packet.py")
    return site


def put_first(monkeypatch, site: Path) -> None:
    """Make `site` the first place the engine is found, undone with `monkeypatch`.

    Only for copies the validator refuses before importing them: modules imported from the copy
    would outlive the undo. Use `imported_from` for a copy that is imported.
    """
    for name in engine_modules():
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.syspath_prepend(str(site))


UNUSABLE = ["missing", "wrong-version", "code-mismatch"]


def make_unusable(monkeypatch, defect: str) -> tuple[str, str | None]:
    """Leave the validator unusable for one of its stable reasons; return that reason and the reported version."""
    if defect == "missing":
        monkeypatch.setitem(sys.modules, PACKAGE + ".context_packet", None)
        return "packet_validator_missing", None
    if defect == "wrong-version":
        real = importlib.metadata.version
        monkeypatch.setattr(importlib.metadata, "version", lambda name: "6.1.0" if name == DISTRIBUTION else real(name))
        return "packet_validator_version_mismatch", "6.1.0"
    assert defect == "code-mismatch"
    put_first(monkeypatch, shadow_site())
    return "packet_validator_code_mismatch", PINNED


@contextlib.contextmanager
def imported_from(site: Path):
    """Resolve the engine from `site` inside the block; restore the original modules afterwards."""
    saved = {name: sys.modules.pop(name) for name in engine_modules()}
    sys.path.insert(0, str(site))
    importlib.invalidate_caches()
    try:
        yield
    finally:
        sys.path.remove(str(site))
        for name in engine_modules():
            del sys.modules[name]
        sys.modules.update(saved)
        importlib.invalidate_caches()
