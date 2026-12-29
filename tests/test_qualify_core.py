"""The gate of the ``evidence-wiki-core`` distribution refuses what it must before anything is published.

Installing the extras needs a package index, so the complete gate runs in CI and not here. These
tests run each of its checks: the release identity against a real repository, the archive checks
against damaged archives, the probe against an installed wheel and against a small package, and the
vector runner against the installed wheel and damaged copies of that installation.
"""

from __future__ import annotations

import base64
import collections
import copy
import functools
import hashlib
import importlib
import importlib.util
import io
import json
import py_compile
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import zipfile
from pathlib import Path

import pytest

import evidence_wiki
from tests import _conformance as conformance
from tests._script_loader import load_module

ROOT = Path(__file__).resolve().parents[1]
TOOL = load_module("qualify_core_under_test", ROOT / "tools/qualify_core.py")
BUILD = TOOL.build_core
METADATA = TOOL.project(ROOT)
VERSION = METADATA["version"]
WHEEL, SDIST = TOOL.artifact_names(VERSION)
INFO = f"evidence_wiki_core-{VERSION}.dist-info/"
PREFIX = f"evidence_wiki_core-{VERSION}/"
MODULES = BUILD.load_map(ROOT)["modules"]


# ----------------------------------------------------------------------------- release identity
def git(root: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false"]
    return subprocess.check_output(["git", "-C", str(root), *identity, *args], text=True).strip()


def dated(text: str) -> str:
    """The distribution's changelog with one heading for its version, dated here."""
    undated = re.sub(rf"(?m)^## {re.escape(VERSION)}\b.*$", "", text)
    assert "# Changelog\n" in undated
    return undated.replace("# Changelog\n", f"# Changelog\n\n## {VERSION} - 2026-01-01\n", 1)


def release_repository(directory: Path, edit=None) -> str:
    """A repository holding copies of the real metadata and changelog, with ``main`` at its one commit."""
    (directory / BUILD.DISTRIBUTION).mkdir(parents=True)
    pyproject = (ROOT / BUILD.DISTRIBUTION / "pyproject.toml").read_text(encoding="utf-8")
    changelog = dated((ROOT / TOOL.CHANGELOG).read_text(encoding="utf-8"))
    files = {f"{BUILD.DISTRIBUTION}/pyproject.toml": pyproject, TOOL.CHANGELOG: changelog}
    if edit:
        edit(files)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8", newline="\n")
    git(directory, "init", "--quiet")
    git(directory, "add", "--all")
    git(directory, "commit", "--quiet", "-m", "release")
    commit = git(directory, "rev-parse", "HEAD")
    git(directory, "update-ref", "refs/remotes/origin/main", commit)
    return commit


def publication(commit: str, tag: str = f"core-v{VERSION}", event: str = "release") -> dict[str, str]:
    return {"RELEASE_TAG": tag, "RELEASE_COMMIT": commit, "GITHUB_EVENT_NAME": event}


def test_a_matching_tag_on_main_is_accepted(tmp_path):
    commit = release_repository(tmp_path)
    assert TOOL.identity(tmp_path, publication(commit)) == VERSION


@pytest.mark.parametrize("tag", [
    "", "core-v", f"v{VERSION}", f"V{VERSION}", f"Core-v{VERSION}", f"core-V{VERSION}", f"CORE-V{VERSION}",
    f"vcore-v{VERSION}", f"core-v{VERSION}.post1", f"core-v{VERSION}-rc1", "core-v0.0.0", f"core-v{VERSION} ",
    f"core-v{VERSION}\n",
])
def test_any_other_tag_is_refused(tmp_path, tag):
    commit = release_repository(tmp_path)
    with pytest.raises(TOOL.Refusal, match="tag"):
        TOOL.identity(tmp_path, publication(commit, tag))


def changed(name: str, old: str, new: str):
    def edit(files):
        assert old in files[name], old
        files[name] = files[name].replace(old, new)
    return edit


HEADING = f"## {VERSION} - 2026-01-01"
PYPROJECT = f"{BUILD.DISTRIBUTION}/pyproject.toml"
DAMAGE = {
    "other-name": (changed(PYPROJECT, 'name = "evidence-wiki-core"', 'name = "evidence-wiki"'),
                   "unexpected project name"),
    "other-version": (changed(PYPROJECT, f'version = "{VERSION}"', 'version = "9.9.9"'), "must equal 'core-v9.9.9'"),
    "no-heading": (changed(TOOL.CHANGELOG, HEADING, "## [Unreleased]"), "no dated heading"),
    "undated": (changed(TOOL.CHANGELOG, HEADING, f"## {VERSION} - Unreleased"), "no dated heading"),
    "bare": (changed(TOOL.CHANGELOG, HEADING, f"## {VERSION}"), "no dated heading"),
    "bracketed": (changed(TOOL.CHANGELOG, HEADING, f"## [{VERSION}] - 2026-01-01"), "no dated heading"),
    "other-heading": (changed(TOOL.CHANGELOG, HEADING, f"## {VERSION}1 - 2026-01-01"), "no dated heading"),
}


@pytest.mark.parametrize("damage", sorted(DAMAGE))
def test_damaged_metadata_or_changelog_is_refused(tmp_path, damage):
    edit, message = DAMAGE[damage]
    commit = release_repository(tmp_path, edit)
    with pytest.raises(TOOL.Refusal, match=message):
        TOOL.identity(tmp_path, publication(commit))


def test_another_checkout_than_the_event_commit_is_refused(tmp_path):
    release_repository(tmp_path)
    with pytest.raises(TOOL.Refusal, match="does not match the release event commit"):
        TOOL.identity(tmp_path, publication("0" * 40))


def commit_past_main(root: Path) -> str:
    git(root, "commit", "--quiet", "--allow-empty", "-m", "past main")
    return git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize("event", ["release", "push", None])
def test_only_a_rehearsal_may_run_on_a_commit_that_is_not_on_main(tmp_path, event):
    release_repository(tmp_path)
    commit = commit_past_main(tmp_path)
    environment = publication(commit, event=event or "release")
    if event is None:
        del environment["GITHUB_EVENT_NAME"]
    with pytest.raises(TOOL.Refusal, match="not on main"):
        TOOL.identity(tmp_path, environment)
    assert TOOL.identity(tmp_path, publication(commit, event="workflow_dispatch")) == VERSION


def test_an_earlier_commit_of_main_is_on_main(tmp_path):
    commit = release_repository(tmp_path)
    git(tmp_path, "update-ref", "refs/remotes/origin/main", commit_past_main(tmp_path))
    git(tmp_path, "checkout", "--quiet", commit)
    assert TOOL.identity(tmp_path, publication(commit)) == VERSION


def test_without_main_a_publication_is_refused(tmp_path):
    commit = release_repository(tmp_path)
    git(tmp_path, "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(TOOL.Refusal, match="not on main"):
        TOOL.identity(tmp_path, publication(commit))


def test_only_a_rehearsal_may_omit_the_tag(tmp_path):
    commit = release_repository(tmp_path)
    with pytest.raises(TOOL.Refusal, match="must supply its release tag"):
        TOOL.identity(tmp_path, publication(commit, ""))
    assert TOOL.identity(tmp_path, publication(commit, "", "workflow_dispatch")) == VERSION
    with pytest.raises(TOOL.Refusal, match="must equal"):
        TOOL.identity(tmp_path, publication(commit, "v" + VERSION, "workflow_dispatch"))


def test_the_identity_command_reads_the_environment(tmp_path, monkeypatch, capsys):
    commit = release_repository(tmp_path)
    monkeypatch.setattr(TOOL, "REPO_ROOT", tmp_path)
    for name, value in publication(commit).items():
        monkeypatch.setenv(name, value)
    assert TOOL.main(["identity"]) == 0
    assert f"evidence-wiki-core {VERSION}" in capsys.readouterr().out
    monkeypatch.setenv("RELEASE_TAG", "v" + VERSION)
    with pytest.raises(TOOL.Refusal):
        TOOL.main(["identity"])


def test_a_git_command_that_fails_fails_the_identity_command(tmp_path, monkeypatch):
    monkeypatch.setattr(TOOL, "REPO_ROOT", tmp_path)  # not a repository
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(TOOL.Refusal, match="exited with 128"):
        TOOL.main(["identity"])


# ----------------------------------------------------------------------------- the outcomes main recorded
RECORDED = f"{TOOL.VECTORS}/_core_canonical.json"


def commit_outcomes(root: Path, change=None, *, on_main: bool = True) -> None:
    """Commit the checkout, after ``change`` to the recorded outcomes, and move ``main`` there unless told not to."""
    if change is not None:
        document = json.loads((root / RECORDED).read_bytes())
        change(document)
        (root / RECORDED).write_bytes(conformance.render_file(document))
    git(root, "add", "--all")
    git(root, "commit", "--quiet", "--allow-empty", "-m", "outcomes")
    if on_main:
        git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def recorded(tmp_path) -> Path:
    """A repository whose ``main`` holds the module map and the recorded outcomes of one script."""
    root = small_checkout(tmp_path / "recorded")
    git(root, "init", "--quiet", "--initial-branch", "main")
    commit_outcomes(root)
    return root


def lose(document: dict) -> None:
    del document["vectors"][0]


def add(name: str):
    return lambda document: document["vectors"].append(document["vectors"][0] | {"id": name})


def alter_outcome(document: dict) -> None:
    document["vectors"][0]["expect"] = {"value": "another"}


def note(action: str, line: str):
    """The ledger entry for the first vector, which replaces ``line``."""
    return lambda document: document["ledger"].append({
        "action": action, "id": json.loads(line)["id"], "previous_sha256": conformance.line_sha256(line), "reason": "r"})


def first_line(root: Path) -> str:
    return conformance.section_lines((root / RECORDED).read_bytes(), "vectors")[0]


def total(root: Path) -> int:
    return len(json.loads((root / RECORDED).read_bytes())["vectors"])


def test_outcomes_that_are_all_there_are_counted(recorded):
    before = total(recorded)
    commit_outcomes(recorded, add("new:one"))
    commit_outcomes(recorded)
    assert TOOL.history(recorded) == {RECORDED: before + 1}


def test_an_outcome_that_main_lost_is_found_in_every_later_commit(recorded):
    line = first_line(recorded)
    commit_outcomes(recorded, lose)
    commit_outcomes(recorded, add("new:one"))  # as many as before
    with pytest.raises(TOOL.Refusal, match=f"{RECORDED}: neither .*: 1, the first {json.loads(line)['id']}$"):
        TOOL.history(recorded)
    document = json.loads((recorded / RECORDED).read_bytes())
    document["vectors"].insert(0, json.loads(line))
    (recorded / RECORDED).write_bytes(conformance.render_file(document))
    commit_outcomes(recorded)
    assert TOOL.history(recorded) == {RECORDED: len(document["vectors"])}


@pytest.mark.parametrize("change,action", [(lose, "retire"), (alter_outcome, "restate")])
def test_an_outcome_may_go_or_change_only_with_an_entry_for_its_line(recorded, change, action):
    line = first_line(recorded)
    commit_outcomes(recorded, change)
    with pytest.raises(TOOL.Refusal, match="neither in the file nor in its ledger"):
        TOOL.history(recorded)
    commit_outcomes(recorded, note(action, line.replace("{", "{ ", 1)))  # the same vector, but not its line
    with pytest.raises(TOOL.Refusal, match="neither in the file nor in its ledger"):
        TOOL.history(recorded)
    commit_outcomes(recorded, note(action, line))
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}


def test_every_version_of_an_outcome_needs_its_entry(recorded):
    first = first_line(recorded)
    commit_outcomes(recorded, alter_outcome)
    second = first_line(recorded)
    commit_outcomes(recorded, lose)
    commit_outcomes(recorded, note("retire", second))
    with pytest.raises(TOOL.Refusal, match="ledger: 1, "):
        TOOL.history(recorded)
    commit_outcomes(recorded, note("restate", first))
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}


@pytest.mark.parametrize("name", [None, "_core_other.json"])
def test_a_vector_file_that_is_gone_or_renamed_is_a_loss(recorded, name):
    if name is None:
        (recorded / RECORDED).unlink()
    else:
        (recorded / RECORDED).rename(recorded / TOOL.VECTORS / name)
    commit_outcomes(recorded)
    with pytest.raises(TOOL.Refusal, match=f"{RECORDED}: neither"):
        TOOL.history(recorded)


@pytest.mark.parametrize("raw", [b"", b"{}\n", b"\xff\n"])
def test_a_vector_file_that_cannot_be_read_is_refused(recorded, raw):
    (recorded / RECORDED).write_bytes(raw)
    with pytest.raises(TOOL.Refusal, match=f"{RECORDED} cannot be read: "):
        TOOL.history(recorded)


def test_the_outcomes_of_a_script_that_no_longer_ships_are_held_too(recorded):
    (recorded / BUILD.DISTRIBUTION / "module-map.json").unlink()
    commit_outcomes(recorded, lose)
    with pytest.raises(TOOL.Refusal, match=f"{RECORDED}: neither"):
        TOOL.history(recorded)


def test_a_rehearsal_is_held_to_what_main_had_and_not_to_its_own_drafts(recorded):
    commit_outcomes(recorded, add("draft:one"), on_main=False)
    commit_outcomes(recorded, lambda document: document["vectors"][-1].update(expect={"value": "x"}), on_main=False)
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}
    commit_outcomes(recorded, lose, on_main=False)
    with pytest.raises(TOOL.Refusal, match="ledger: 1, "):
        TOOL.history(recorded)


def test_the_drafts_of_a_merged_branch_were_never_on_main(recorded):
    git(recorded, "checkout", "--quiet", "-b", "branch")
    commit_outcomes(recorded, add("draft:one"), on_main=False)
    commit_outcomes(recorded, lambda document: document["vectors"][-1].update(expect={"value": "x"}), on_main=False)
    git(recorded, "checkout", "--quiet", "main")
    git(recorded, "merge", "--quiet", "--no-ff", "-m", "merge", "branch")
    commit_outcomes(recorded)
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}
    git(recorded, "checkout", "--quiet", "branch")  # a commit that main contains, but not along its first parents
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}
    git(recorded, "checkout", "--quiet", "main")
    commit_outcomes(recorded, lambda document: document["vectors"].pop())
    with pytest.raises(TOOL.Refusal, match="the first draft:one"):
        TOOL.history(recorded)


def test_an_earlier_commit_is_not_held_to_what_main_recorded_later(recorded):
    commit = git(recorded, "rev-parse", "HEAD")
    commit_outcomes(recorded, add("later:one"))
    git(recorded, "checkout", "--quiet", commit)
    assert TOOL.history(recorded) == {RECORDED: total(recorded)}


def test_outcomes_are_not_compared_with_a_part_of_the_history(recorded, tmp_path):
    commit_outcomes(recorded, lose)
    commit_outcomes(recorded, add("new:one"))
    git(tmp_path, "clone", "--quiet", "--depth", "1", recorded.as_uri(), "shallow")
    with pytest.raises(TOOL.Refusal, match="shallow"):
        TOOL.history(tmp_path / "shallow")


def test_a_main_without_recorded_outcomes_is_refused(recorded):
    git(recorded, "checkout", "--quiet", "--orphan", "other")
    git(recorded, "rm", "--quiet", "-r", "--cached", ".")
    (recorded / "unrelated").write_text("x", encoding="utf-8")
    git(recorded, "add", "unrelated")
    git(recorded, "commit", "--quiet", "-m", "no outcomes")
    git(recorded, "update-ref", "refs/remotes/origin/main", "HEAD")
    with pytest.raises(TOOL.Refusal, match="no version of"):
        TOOL.history(recorded)


def test_the_history_command_says_how_many_outcomes_there_are(recorded, monkeypatch, capsys):
    monkeypatch.setattr(TOOL, "REPO_ROOT", recorded)
    assert TOOL.main(["history"]) == 0
    assert capsys.readouterr().out == f"{total(recorded)} recorded outcomes in 1 files; none that main had is lost\n"
    git(recorded, "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(TOOL.Refusal, match="exited with 128"):
        TOOL.main(["history"])


# ----------------------------------------------------------------------------- the archives
@pytest.fixture(scope="module")
def archives(tmp_path_factory) -> tuple[Path, Path]:
    return TOOL.build_twice(ROOT, tmp_path_factory.mktemp("builds"), VERSION)


@pytest.fixture(scope="module")
def tree() -> dict[str, bytes]:
    return BUILD.plan(ROOT)


def test_the_built_archives_are_accepted(archives, tree):
    TOOL.check_archives(*archives, tree, METADATA)


def rewrite_wheel(source: Path, target: Path, edit) -> None:
    with zipfile.ZipFile(source) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    edit(members)
    with zipfile.ZipFile(target, "w") as archive:
        for name, content in members.items():
            entry = zipfile.ZipInfo(name)
            if content is None:  # a symbolic link
                entry.external_attr, content = (stat.S_IFLNK | 0o777) << 16, b"elsewhere"
            archive.writestr(entry, content)


def rewrite_sdist(source: Path, target: Path, edit) -> None:
    with tarfile.open(source) as archive:
        members = {member.name: archive.extractfile(member).read() for member in archive if member.isfile()}
    edit(members)
    with tarfile.open(target, "w:gz") as archive:
        for name, content in members.items():
            entry = tarfile.TarInfo(name.rstrip("/"))
            if name.endswith("/"):
                entry.type = tarfile.DIRTYPE
                archive.addfile(entry)
                continue
            if content is None:
                entry.type, entry.linkname = tarfile.SYMTYPE, "elsewhere"
                archive.addfile(entry)
                continue
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))


def put(name, content):
    return lambda members: members.__setitem__(name, content)


def drop(name):
    return lambda members: members.pop(name)


def alter(name, old: str, new: str):
    def edit(members):
        assert old.encode() in members[name], old
        members[name] = members[name].replace(old.encode(), new.encode(), 1)
    return edit


def record_rows(change):
    def edit(members):
        rows = members[INFO + "RECORD"].decode("utf-8").splitlines(keepends=True)
        members[INFO + "RECORD"] = "".join(change(rows)).encode("utf-8")
    return edit


CANONICAL = "evidence_wiki_core/_core_canonical.py"
RECORDS = "Requires-Dist: pyyaml>=6.0; extra == 'records'\n"
WHEEL_DAMAGE = {
    "changed-module": (alter(CANONICAL, "sort_keys=True", "sort_keys=False"), "other bytes"),
    "changed-build-record": (alter("evidence_wiki_core/_build.py", "sha256:", "sha256:0"), "other bytes"),
    "changed-license": (put(INFO + "licenses/LICENSE", b"none\n"), "other bytes"),
    "missing-module": (drop("evidence_wiki_core/quotes.py"), "wrong members"),
    "missing-marker": (drop("evidence_wiki_core/py.typed"), "wrong members"),
    "missing-record": (drop(INFO + "RECORD"), "wrong members"),
    "extra-module": (put("evidence_wiki_core/extra.py", b""), "wrong members"),
    "extra-top-level": (put("evidence_wiki/__init__.py", b""), "wrong members"),
    "extra-entry-point": (put(INFO + "entry_points.txt", b"[console_scripts]\n"), "wrong members"),
    "linked-member": (put(CANONICAL, None), "link"),
    "other-name": (alter(INFO + "METADATA", "Name: evidence-wiki-core", "Name: evidence-wiki"), "Name"),
    "other-version": (alter(INFO + "METADATA", f"Version: {VERSION}\n", "Version: 9.9.9\n"), "Version"),
    "other-python": (alter(INFO + "METADATA", "Requires-Python: >=3.14", "Requires-Python: >=3.13"), "Requires-Python"),
    "base-dependency": (alter(INFO + "METADATA", RECORDS, RECORDS + "Requires-Dist: pyyaml>=6.0\n"), "dependency"),
    "dropped-dependency": (alter(INFO + "METADATA", RECORDS, ""), "dependency"),
    "extra-extra": (alter(INFO + "METADATA", RECORDS, RECORDS + "Provides-Extra: more\n"), "extras"),
    "impure": (alter(INFO + "WHEEL", "Root-Is-Purelib: true", "Root-Is-Purelib: false"), "pure-Python"),
    "platform-tag": (alter(INFO + "WHEEL", "py3-none-any", "cp314-cp314-linux_x86_64"), "pure-Python"),
    "other-wheel-version": (alter(INFO + "WHEEL", "Wheel-Version: 1.0", "Wheel-Version: 1.9"), "pure-Python"),
    "missing-record-row": (record_rows(lambda rows: rows[1:]), "RECORD inventory"),
    "wrong-record-hash": (record_rows(lambda rows: [rows[0].replace("sha256=", "sha256=x"), *rows[1:]]),
                          "RECORD hash/size"),
    "hashed-record-itself": (alter(INFO + "RECORD", "RECORD,,", "RECORD,sha256=x,1"), "un-hashed"),
    "other-readme": (alter(INFO + "METADATA", "# evidence-wiki-core", "# evidence-wiki"), "README"),
    "stray-directory": (put("evidence_wiki/", b""), "unbound archive directory"),
}
SDIST_DAMAGE = {
    "changed-module": (alter(PREFIX + CANONICAL, "sort_keys=True", "sort_keys=False"), "other bytes"),
    "changed-pyproject": (alter(PREFIX + "pyproject.toml", "hatchling", "setuptools"), "other bytes"),
    "missing-changelog": (drop(PREFIX + "CHANGELOG.md"), "wrong members"),
    "missing-metadata": (drop(PREFIX + "PKG-INFO"), "wrong members"),
    "extra-file": (put(PREFIX + "tests/test_private.py", b""), "wrong members"),
    "second-root": (put("other/file", b""), "one shared project root"),
    "linked-member": (put(PREFIX + CANONICAL, None), "link"),
    "other-version": (alter(PREFIX + "PKG-INFO", f"Version: {VERSION}\n", "Version: 9.9.9\n"), "Version"),
    "extra-extra": (alter(PREFIX + "PKG-INFO", RECORDS, RECORDS + "Provides-Extra: more\n"), "extras"),
    "other-readme": (alter(PREFIX + "PKG-INFO", "# evidence-wiki-core", "# evidence-wiki"), "README"),
    "stray-directory": (put(PREFIX + "tests/", b""), "unbound archive directory"),
}


@pytest.mark.parametrize("damage", sorted(WHEEL_DAMAGE))
def test_a_damaged_wheel_is_refused(archives, tree, tmp_path, damage):
    edit, message = WHEEL_DAMAGE[damage]
    rewrite_wheel(archives[0], tmp_path / WHEEL, edit)
    with pytest.raises(TOOL.Refusal, match=message):
        TOOL.check_archives(tmp_path / WHEEL, archives[1], tree, METADATA)


@pytest.mark.parametrize("damage", sorted(SDIST_DAMAGE))
def test_a_damaged_source_archive_is_refused(archives, tree, tmp_path, damage):
    edit, message = SDIST_DAMAGE[damage]
    rewrite_sdist(archives[1], tmp_path / SDIST, edit)
    with pytest.raises(TOOL.Refusal, match=message):
        TOOL.check_archives(archives[0], tmp_path / SDIST, tree, METADATA)


def test_a_source_archive_below_another_root_is_refused(archives, tree, tmp_path):
    def move(members):
        for name in list(members):
            members["evidence_wiki-1/" + name.removeprefix(PREFIX)] = members.pop(name)
    rewrite_sdist(archives[1], tmp_path / SDIST, move)
    with pytest.raises(TOOL.Refusal, match="source archive root"):
        TOOL.check_archives(archives[0], tmp_path / SDIST, tree, METADATA)


@pytest.mark.parametrize("kind", [0, 1], ids=["wheel", "sdist"])
def test_a_truncated_or_renamed_archive_is_refused(archives, tree, tmp_path, kind):
    pair = list(archives)
    truncated = tmp_path / pair[kind].name
    truncated.write_bytes(pair[kind].read_bytes()[:200])
    renamed = shutil.copyfile(pair[kind], tmp_path / f"other-{pair[kind].name}")
    for replacement, message in ((truncated, "cannot be accepted"), (renamed, "archive names")):
        with pytest.raises(TOOL.Refusal, match=message):
            TOOL.check_archives(*[replacement if index == kind else path for index, path in enumerate(pair)],
                                tree, METADATA)


@pytest.mark.parametrize("damage", ["wheel-bytes", "sdist-bytes", "missing", "extra"])
def test_two_builds_must_write_the_same_files(archives, tmp_path, damage):
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
        for archive in archives:
            shutil.copyfile(archive, tmp_path / name / archive.name)
    TOOL.check_identical(tmp_path / "first", tmp_path / "second", (WHEEL, SDIST))
    if damage.endswith("-bytes"):
        (tmp_path / "second" / (WHEEL if damage == "wheel-bytes" else SDIST)).write_bytes(b"other")
    elif damage == "missing":
        (tmp_path / "second" / WHEEL).unlink()
    else:
        (tmp_path / "second" / "notes.txt").write_bytes(b"")
    with pytest.raises(TOOL.Refusal, match="differs between two builds|the build wrote"):
        TOOL.check_identical(tmp_path / "first", tmp_path / "second", (WHEEL, SDIST))


def test_a_build_that_is_not_reproducible_is_refused(archives, tmp_path, monkeypatch):
    def build(tree, outdir, root):
        outdir.mkdir()
        for archive in archives:
            (outdir / archive.name).write_bytes(archive.read_bytes() + outdir.name.encode())

    monkeypatch.setattr(BUILD, "build", build)
    with pytest.raises(TOOL.Refusal, match="differs between two builds"):
        TOOL.build_twice(ROOT, tmp_path, VERSION)


# ----------------------------------------------------------------------------- the gate
@functools.cache
def kept_by(extra, beside) -> dict:
    return TOOL.vector_expectation(ROOT, extra, beside)


def reported(extra, beside) -> dict:
    """What the runner reports of an installation that keeps every recorded outcome."""
    return {stem: {key: value for key, value in row.items() if key != "there"} | {"failed": [], "other": []}
            for stem, row in copy.deepcopy(kept_by(extra, beside)).items()}


@pytest.fixture
def listed(monkeypatch):
    """The gate without its look at the README, which has a test of its own."""
    monkeypatch.setattr(TOOL, "check_unfrozen", lambda root, scripts: None)


@pytest.fixture
def steps(archives, monkeypatch, listed):
    """The gate with its build, twine and installations replaced, recording what it installs."""
    record = []

    def build_twice(root, scratch, version):
        return tuple(Path(shutil.copyfile(path, scratch / path.name)) for path in archives)

    def install(artifact, extra, directory, beside=None):
        record.append(("install", artifact.name, extra, artifact.read_bytes(), beside))
        return directory / "bin" / "python"

    def run_vectors(python, root, folder, built):
        _, extra, beside = TOOL.INSTALLATIONS[int(folder.parent.name.removeprefix("use-"))]
        record.append(("vectors", python.parents[1].name, folder.parent.name))
        return reported(extra, beside)

    monkeypatch.setattr(TOOL, "run_vectors", run_vectors)
    monkeypatch.setattr(TOOL, "build_twice", build_twice)
    monkeypatch.setattr(TOOL, "run", lambda argv, *, cwd: record.append(("run", argv[1:4])))
    monkeypatch.setattr(TOOL, "install", install)
    monkeypatch.setattr(TOOL, "exercise", lambda python, expectation, scratch: record.append(("probe", expectation)))
    return record


def test_the_gate_installs_every_combination_and_keeps_the_bytes_it_installed(steps, archives, tmp_path):
    digests = TOOL.gate(ROOT, tmp_path / "out")
    assert steps[0] == ("run", ["-m", "twine", "check"])
    # Installations run at the same time, so what they did is compared in no order.
    installed = collections.Counter((row[1], row[2], row[4]) for row in steps if row[0] == "install")
    assert installed == collections.Counter([(WHEEL, None, None), (WHEEL, "records", None),
                                             (WHEEL, "snapshots", None), (SDIST, "snapshots", None),
                                             (WHEEL, "records", "llm-wiki-engine==6.4.0")])
    # The vectors of each installation run in its own environment.
    assert sorted(row[1:] for row in steps if row[0] == "vectors") == [
        (f"environment-{number}", f"use-{number}") for number in range(5)]
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == sorted((WHEEL, SDIST)) == sorted(digests)
    for row in (row for row in steps if row[0] == "install"):
        assert (tmp_path / "out" / row[1]).read_bytes() == row[3]
    probes = [row[1] for row in steps if row[0] == "probe"]
    assert sorted((len(probe["covered"]) < len(MODULES), "llm_wiki_engine" in probe["present"]) for probe in probes) == [
        (False, True), (False, True), (True, False), (True, False), (True, True)]
    assert all({"snapshot", "trust", "market", "packet"} <= set(probe) for probe in probes)


@pytest.mark.parametrize("failing", ["build_twice", "check_archives", "run", "install", "exercise", "run_vectors",
                                     "check_unfrozen"])
def test_a_gate_that_fails_keeps_nothing(steps, monkeypatch, tmp_path, failing):
    def fail(*args, **kwargs):
        raise TOOL.Refusal(failing)

    monkeypatch.setattr(TOOL, failing, fail)
    with pytest.raises(TOOL.Refusal):
        TOOL.gate(ROOT, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_gate_refuses_an_archive_that_changed_after_it_was_inspected(steps, monkeypatch, tmp_path):
    def install(artifact, extra, directory, beside=None):
        artifact.write_bytes(b"replaced")
        return directory / "bin" / "python"

    monkeypatch.setattr(TOOL, "install", install)
    with pytest.raises(TOOL.Refusal, match="changed while it was qualified"):
        TOOL.gate(ROOT, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_gate_writes_only_into_a_new_or_empty_directory(steps, tmp_path):
    (tmp_path / "stale.whl").write_bytes(b"")
    for target in (tmp_path, tmp_path / "stale.whl"):
        with pytest.raises(TOOL.Refusal, match="new or empty"):
            TOOL.gate(ROOT, target)
    assert not steps


@pytest.mark.parametrize("kind", [0, 1], ids=["wheel", "sdist"])
def test_twine_must_accept_both_archives_without_a_warning(archives, tmp_path, monkeypatch, listed, kind):
    def undescribed(members):
        name = INFO + "METADATA" if kind == 0 else PREFIX + "PKG-INFO"
        headers = members[name].partition(b"\n\n")[0]
        members[name] = headers.replace(b"\nDescription-Content-Type: text/markdown", b"") + b"\n"

    pair = list(archives)
    (rewrite_wheel, rewrite_sdist)[kind](archives[kind], tmp_path / archives[kind].name, undescribed)
    pair[kind] = tmp_path / archives[kind].name
    monkeypatch.setattr(TOOL, "build_twice", lambda root, scratch, version: tuple(
        Path(shutil.copyfile(path, scratch / path.name)) for path in pair))
    monkeypatch.setattr(TOOL, "check_archives", lambda *args: None)  # so that twine alone judges them
    monkeypatch.setattr(TOOL, "install", lambda *args: pytest.fail("twine accepted a warning"))
    with pytest.raises(TOOL.Refusal, match="twine check"):
        TOOL.gate(ROOT, None)


def test_the_gate_command_keeps_the_archives_in_the_directory_it_is_given(steps, tmp_path, capsys):
    assert TOOL.main(["gate", "--outdir", str(tmp_path / "out")]) == 0
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == sorted((WHEEL, SDIST))
    assert f"  {WHEEL}\n" in capsys.readouterr().out


def test_the_gate_command_fails_when_the_distribution_cannot_be_built(steps, monkeypatch):
    def refuse(*args):
        raise BUILD.Refusal(["a script is missing"])

    monkeypatch.setattr(TOOL, "build_twice", refuse)
    with pytest.raises(TOOL.Refusal, match="cannot be built: a script is missing"):
        TOOL.main(["gate"])


def test_installations_use_pip_in_a_new_environment(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(TOOL, "run", lambda argv, *, cwd: calls.append(argv))
    artifact = tmp_path / WHEEL
    python = TOOL.install(artifact, "records", tmp_path / "environment")
    assert calls[0] == [sys.executable, "-m", "venv", str(tmp_path / "environment")]
    assert calls[1][:5] == [str(python), "-I", "-m", "pip", "install"]
    assert calls[1][-1] == f"evidence-wiki-core[records] @ {artifact.as_uri()}"
    assert not any("uv" == Path(part).name for call in calls for part in call)
    TOOL.install(artifact, None, tmp_path / "other")
    assert calls[-1][-1] == f"evidence-wiki-core @ {artifact.as_uri()}"
    TOOL.install(artifact, "records", tmp_path / "beside", "llm-wiki-engine==6.4.0")
    assert calls[-1][-2:] == [f"evidence-wiki-core[records] @ {artifact.as_uri()}", "llm-wiki-engine==6.4.0"]


def test_each_installation_is_expected_to_hold_what_its_extra_declares():
    extras = (None, *METADATA["optional-dependencies"])
    by_extra = {extra: TOOL.installation_expectation(ROOT, extra) for extra in extras}
    assert set(METADATA["optional-dependencies"]) == {extra for _, extra, _ in TOOL.INSTALLATIONS if extra}
    assert ("wheel", None, None) in TOOL.INSTALLATIONS and ("sdist", "snapshots", None) in TOOL.INSTALLATIONS
    # The engine beside is another one than the pinned engine, which the extra that needs it installs.
    ((_, extra, beside),) = [row for row in TOOL.INSTALLATIONS if row[2]]
    assert extra == "records" and beside.partition("==")[0] == "llm-wiki-engine"
    assert beside not in METADATA["optional-dependencies"]["snapshots"]
    assert TOOL.installation_expectation(ROOT, extra, beside)["present"] == ["llm_wiki_engine", "yaml"]
    needing = {extra: {name for name, module in MODULES.items() if module["extra"] == extra} for extra in by_extra}
    assert set(by_extra[None]["covered"]) == needing[None]
    assert set(by_extra["records"]["covered"]) == needing[None] | needing["records"]
    assert set(by_extra["snapshots"]["covered"]) == set(MODULES)
    assert [by_extra[extra]["present"] for extra in (None, "records", "snapshots")] == [
        [], ["yaml"], ["llm_wiki_engine", "tzdata", "yaml"]]
    digest = evidence_wiki.contract()["verification_core"]["source_digest"]
    assert all(row["source_digest"] == digest and row["version"] == VERSION for row in by_extra.values())


# ----------------------------------------------------------------------------- the probe
PROBE = load_module("core_probe_under_test", ROOT / TOOL.PROBE)


def test_every_public_module_has_work_to_do():
    assert set(PROBE.WORK) == set(MODULES)


@pytest.fixture(scope="module")
def samples() -> dict:
    return TOOL.sample_inputs(ROOT)


def test_the_probe_uses_every_module_of_the_built_wheel(archives, samples, tmp_path):
    with zipfile.ZipFile(archives[0]) as archive:
        archive.extractall(tmp_path / "installed")  # noqa: S202 -- the wheel this module built
    (tmp_path / "samples.json").write_text(json.dumps(samples), encoding="utf-8")
    dependencies = {str(Path(importlib.util.find_spec(name).origin).parents[1])
                    for name in ("llm_wiki_engine", "tzdata", "yaml")}
    program = f"""
import importlib, json, runpy, sys
sys.path[:0] = [{str(tmp_path / "installed")!r}]
sys.path += {sorted(dependencies)!r}
probe = runpy.run_path({str(ROOT / TOOL.PROBE)!r})
samples = json.load(open({str(tmp_path / "samples.json")!r}, encoding="utf-8"))
for name, work in probe["WORK"].items():
    work(importlib.import_module("evidence_wiki_core." + name), samples)
    print(name)
"""
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", program], cwd=tmp_path,
                            capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    assert sorted(result.stdout.split()) == sorted(MODULES)


@pytest.fixture(scope="module")
def base_environment(archives, tmp_path_factory) -> Path:
    """The wheel without extras, installed by pip; it has no dependencies, so no index is needed."""
    directory = tmp_path_factory.mktemp("environment")
    subprocess.run([sys.executable, "-m", "venv", str(directory / "venv")], check=True)
    python = directory / "venv/bin/python"
    subprocess.run([str(python), "-I", "-m", "pip", "install", "--quiet", "--no-index", "--disable-pip-version-check",
                    str(archives[0])], check=True, cwd=directory)
    return python


def test_the_probe_accepts_the_installed_base_wheel(base_environment, samples, tmp_path):
    TOOL.exercise(base_environment, TOOL.installation_expectation(ROOT, None) | samples, tmp_path)


def wrong(name, value):
    return lambda expectation: expectation.__setitem__(name, value)


def cover(name):
    return lambda expectation: expectation["covered"].append(name)


def rename_extra(expectation):
    expectation["modules"]["records"] = "other"


PROBE_DAMAGE = {
    "another-version": (wrong("version", "9.9.9"), "expected 9.9.9"),
    "another-digest": (wrong("source_digest", "sha256:" + "0" * 64), "source digest"),
    "expected-distribution-absent": (wrong("present", ["yaml"]), "yaml is not installed"),
    "covered-module-without-its-extra": (cover("records"), "which evidence_wiki_core.records needs"),
    "refusal-naming-another-extra": (rename_extra, "records refused with"),
}


@pytest.mark.parametrize("damage", sorted(PROBE_DAMAGE))
def test_the_probe_refuses_an_installation_that_is_not_what_was_built(
        base_environment, samples, tmp_path, capfd, damage):
    edit, message = PROBE_DAMAGE[damage]
    expectation = copy.deepcopy(TOOL.installation_expectation(ROOT, None) | samples)
    edit(expectation)
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.exercise(base_environment, expectation, tmp_path)
    assert message in capfd.readouterr().err


def test_the_probe_refuses_a_checkout_on_its_path(base_environment, samples, tmp_path, capfd):
    # Calling the environment's parent the checkout puts the environment's own folders inside it.
    expectation = TOOL.installation_expectation(ROOT, None) | samples
    expectation["checkout"] = str(base_environment.parents[1])
    with pytest.raises(TOOL.Refusal):
        TOOL.exercise(base_environment, expectation, tmp_path)
    assert "the checkout is importable" in capfd.readouterr().err


def test_the_probe_refuses_a_package_from_outside_the_environment(base_environment, archives, samples, tmp_path):
    with zipfile.ZipFile(archives[0]) as archive:
        archive.extractall(tmp_path / "elsewhere")  # noqa: S202 -- the wheel this module built
    (tmp_path / "expectation.json").write_text(
        json.dumps(TOOL.installation_expectation(ROOT, None) | samples), encoding="utf-8")
    program = (f"import runpy, sys; sys.path.insert(0, {str(tmp_path / 'elsewhere')!r}); "
               f"runpy.run_path({str(ROOT / TOOL.PROBE)!r})['main'](['expectation.json'])")
    result = subprocess.run([str(base_environment), "-I", "-B", "-c", program], cwd=tmp_path,
                            capture_output=True, encoding="utf-8", check=False)
    assert result.returncode == 1 and "was imported from" in result.stderr, result.stderr


# A package with one module that the installation covers and one, ``snapshots``, that it does not.
SMALL_PACKAGE = {
    "evidence_wiki_core/__init__.py": "__version__ = '1.0'\n"
                                      "def identity():\n"
                                      "    return {'version': '1.0', 'source_digest': 'sha256:small'}\n",
    "evidence_wiki_core/alpha.py": "__all__ = ['work']\ndef work():\n    pass\n",
    "evidence_wiki_core/snapshots.py": "class SnapshotInvalid(Exception):\n    pass\n"
                                       "def qualify_source(source, files):\n"
                                       "    raise SnapshotInvalid('snapshot_packet_validator_missing')\n",
    "yaml.py": "",
}


@pytest.fixture(scope="module")
def small_environment(tmp_path_factory) -> tuple[Path, Path]:
    """A virtual environment without pip, and its empty ``site-packages``."""
    directory = tmp_path_factory.mktemp("small") / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(directory)], check=True)
    python = directory / "bin/python"
    site = subprocess.check_output(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], encoding="utf-8")
    return python, Path(site.strip())


def probe_small_package(environment, tmp_path, *, files=None, installer="pip", distribution="1.0", before=""):
    """Install the small package by hand, with ``files`` replaced, and run the probe's ``main`` on it."""
    python, site = environment
    shutil.rmtree(site)
    info = f"evidence_wiki_core-{distribution}.dist-info"
    metadata = f"Metadata-Version: 2.1\nName: evidence-wiki-core\nVersion: {distribution}\n"
    installed = SMALL_PACKAGE | (files or {}) | {f"{info}/METADATA": metadata, f"{info}/INSTALLER": installer + "\n"}
    for name, text in installed.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(text, encoding="utf-8", newline="\n")
    expectation = {"checkout": str(tmp_path / "checkout"), "version": "1.0", "source_digest": "sha256:small",
                   "present": ["yaml"], "modules": {"alpha": "records", "snapshots": "snapshots"},
                   "covered": ["alpha"], "packet": ""}
    (tmp_path / "expectation.json").write_text(json.dumps(expectation), encoding="utf-8", newline="\n")
    program = (f"import runpy, sys\nprobe = runpy.run_path({str(ROOT / TOOL.PROBE)!r})\n"
               f"probe['WORK']['alpha'] = lambda module, inputs: module.work()\n{before}"
               "probe['main'](['expectation.json'])")
    return subprocess.run([str(python), "-I", "-B", "-c", program], cwd=tmp_path,
                          capture_output=True, encoding="utf-8", check=False)


def test_the_probe_accepts_the_small_package(small_environment, tmp_path):
    result = probe_small_package(small_environment, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "1 of 2 modules used" in result.stdout


def module(name: str, old: str, new: str) -> dict:
    path = f"evidence_wiki_core/{name}.py"
    assert old in SMALL_PACKAGE[path], old
    return {"files": {path: SMALL_PACKAGE[path].replace(old, new)}}


SMALL_DAMAGE = {
    "work-that-fails": (module("alpha", "pass", "raise RuntimeError('alpha does not work')"), "alpha does not work"),
    "another-installer": ({"installer": "uv"}, "was not installed by pip"),
    "no-virtual-environment": ({"before": "sys.base_prefix = sys.prefix\n"}, "not running in a virtual environment"),
    "undefined-name": (module("alpha", "['work']", "['work', 'gone']"), "alpha lacks a name it declares"),
    "another-package-version": (module("__init__", "__version__ = '1.0'", "__version__ = '2.0'"),
                                "versions ['1.0', '2.0']"),
    "another-identity-version": (module("__init__", "'version': '1.0'", "'version': '2.0'"),
                                 "versions ['1.0', '2.0']"),
    "another-distribution-version": ({"distribution": "2.0"}, "versions ['1.0', '2.0']"),
    "packet-qualified-without-the-engine": (
        module("snapshots", "raise SnapshotInvalid('snapshot_packet_validator_missing')", "pass"),
        "did not raise SnapshotInvalid"),
    "another-refusal-without-the-engine": (
        module("snapshots", "snapshot_packet_validator_missing", "snapshot_broken"), "without the engine"),
}


@pytest.mark.parametrize("damage", sorted(SMALL_DAMAGE))
def test_the_probe_refuses_a_small_package_with_one_thing_wrong(small_environment, tmp_path, damage):
    changes, message = SMALL_DAMAGE[damage]
    result = probe_small_package(small_environment, tmp_path, **changes)
    assert result.returncode == 1 and message in result.stderr, result.stderr


def test_the_probe_expects_an_engine_without_the_extra_to_be_of_another_version(small_environment, tmp_path):
    beside = {"files": {"llm_wiki_engine.py": ""}, "before": "import json\nload = json.loads\njson.loads = "
              "lambda text: load(text) | {'present': ['llm_wiki_engine', 'yaml']}\n"}
    refused = probe_small_package(small_environment, tmp_path, **beside)
    assert refused.returncode == 1 and "without the engine" in refused.stderr, refused.stderr
    beside["files"] |= module("snapshots", "validator_missing", "validator_version_mismatch")["files"]
    accepted = probe_small_package(small_environment, tmp_path, **beside)
    assert accepted.returncode == 0, accepted.stderr


def test_the_probe_refuses_a_module_from_another_folder(small_environment, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/alpha.py").write_text(SMALL_PACKAGE["evidence_wiki_core/alpha.py"], encoding="utf-8",
                                                 newline="\n")
    package = SMALL_PACKAGE["evidence_wiki_core/__init__.py"]
    moved = package + f"__path__.insert(0, {str(tmp_path / 'elsewhere')!r})\n"
    result = probe_small_package(small_environment, tmp_path, files={"evidence_wiki_core/__init__.py": moved})
    assert result.returncode == 1 and "alpha was imported from" in result.stderr, result.stderr


# ----------------------------------------------------------------------------- the vectors
SCRIPTS = BUILD.load_map(ROOT)["scripts"]
VECTOR_FILES = TOOL.vector_files(ROOT, SCRIPTS)
ENGINE_BESIDE = "llm-wiki-engine==6.4.0"
PIN = TOOL.pinned_versions(METADATA)["llm-wiki-engine"]


@functools.cache
def built_once() -> dict:
    covered = TOOL.installation_expectation(ROOT, None)["covered"]
    return TOOL.built_expectation(ROOT, covered, BUILD.plan(ROOT))


def built() -> dict:
    """What an installation of the base wheel of this checkout is held to; a test may change it."""
    return copy.deepcopy(built_once())


def site_packages(python: Path) -> Path:
    (found,) = (python.parents[1] / "lib").glob("python*/site-packages")
    return found


@pytest.fixture
def damaged(base_environment, tmp_path) -> tuple[Path, Path]:
    """A copy of the installed base wheel that a test may change: its interpreter and ``site-packages``."""
    shutil.copytree(base_environment.parents[1], tmp_path / "copy", symlinks=True)
    python = tmp_path / "copy/bin/python"
    return python, site_packages(python)


def small_checkout(directory: Path, stem: str = "_core_canonical") -> Path:
    """A checkout with the real module map and one vector file, for runs that are about the installation."""
    for name in (f"{BUILD.DISTRIBUTION}/module-map.json", f"{BUILD.DISTRIBUTION}/pyproject.toml",
                 f"{TOOL.VECTORS}/{stem}.json"):
        (directory / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, directory / name)
    return directory


def change_and_record(site: Path, name: str, old: str, new: str) -> str:
    """Change an installed file and its RECORD row with it, as a build of other source would have written both.

    Return the file's new SHA-256, for a test whose build is meant to have written it so.
    """
    path = site / name
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    assert old in text, old
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    content = path.read_bytes()
    digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode("ascii").rstrip("=")
    record = site / f"{INFO}RECORD"
    rows = record.read_text(encoding="utf-8").splitlines()
    kept = [row for row in rows if not row.startswith(f"{name},")]
    record.write_text("".join(row + "\n" for row in [*kept, f"{name},sha256={digest},{len(content)}"]),
                      encoding="utf-8", newline="\n")
    return hashlib.sha256(content).hexdigest()


def test_the_installed_base_wheel_keeps_every_recorded_outcome_it_can_run(base_environment, tmp_path):
    report = TOOL.run_vectors(base_environment, ROOT, tmp_path / "use", built())
    assert TOOL.check_vectors(TOOL.vector_expectation(ROOT, None, None), report, False) == []
    assert set(report) == set(VECTOR_FILES)
    for stem, path in VECTOR_FILES.items():
        document = json.loads(path.read_bytes())
        ran = 0 if document["capture"]["dependencies"] else sum("needs" not in row for row in document["vectors"])
        assert (report[stem]["ran"], report[stem]["total"]) == (ran, len(document["vectors"])), stem
        assert report[stem]["ran"] + sum(report[stem]["left_out"].values()) == report[stem]["total"], stem
    # Only the runner, what it imports and the vector files are beside it; no script is.
    copied = {path.relative_to(tmp_path / "use").as_posix() for path in (tmp_path / "use").rglob("*")
              if path.is_file() and "bytecode" not in path.parts and "__pycache__" not in path.parts}
    assert copied == {"run_vectors.py", "expectation.json", "report.json", *TOOL.HARNESS,
                      *(f"{TOOL.VECTORS}/{stem}.json" for stem in VECTOR_FILES)}


def test_another_outcome_in_the_installed_package_is_found(damaged, tmp_path):
    python, site = damaged
    wrong = built()
    wrong["files"][CANONICAL] = change_and_record(site, CANONICAL, "sort_keys=True", "sort_keys=False")
    root = small_checkout(tmp_path / "checkout")
    report = TOOL.run_vectors(python, root, tmp_path / "use", wrong)
    assert report["_core_canonical"]["failed"]
    problems = TOOL.check_vectors(TOOL.vector_expectation(root, None, None), report, False)
    assert len(problems) == 1 and "vectors differ" in problems[0], problems


def test_a_class_of_the_installed_package_is_compared_by_its_flat_name(damaged, tmp_path):
    """A refusal class under another name of the package is not the recorded class."""
    python, site = damaged
    # ``_core_shapes`` raises this class without exposing it, so vectors record the name of its module.
    name, wrong = "evidence_wiki_core/_core_bounds.py", built()
    wrong["files"][name] = change_and_record(
        site, name, "class EvidenceInvalid(ValueError):",
        "class EvidenceInvalid(ValueError):\n    __module__ = 'evidence_wiki_core._core_canonical'")
    root = small_checkout(tmp_path / "checkout", "_core_shapes")
    assert TOOL.run_vectors(python, root, tmp_path / "use", wrong)["_core_shapes"]["failed"]


INSTALLATION_DAMAGE = {
    "changed-file": (lambda site: (site / CANONICAL).write_bytes((site / CANONICAL).read_bytes() + b"\n"),
                     "does not match its RECORD row"),
    "changed-file-of-the-same-size": (
        lambda site: (site / CANONICAL).write_bytes((site / CANONICAL).read_bytes().replace(b"True", b"None", 1)),
        "does not match its RECORD row"),
    "added-file": (lambda site: (site / "evidence_wiki_core/extra.py").write_bytes(b""), "not the ones RECORD lists"),
    "removed-file": (lambda site: (site / "evidence_wiki_core/py.typed").unlink(), "not the ones RECORD lists"),
    "flat-script": (lambda site: shutil.copyfile(ROOT / BUILD.SCRIPTS / "_core_canonical.py",
                                                 site / "_core_canonical.py"), "_core_canonical is importable"),
    "the-root-package": (lambda site: (site / "evidence_wiki.py").write_bytes(b""), "evidence_wiki is importable"),
}


@pytest.mark.parametrize("damage", sorted(INSTALLATION_DAMAGE))
def test_the_runner_refuses_an_installation_with_one_thing_wrong(damaged, tmp_path, capfd, damage):
    python, site = damaged
    change, message = INSTALLATION_DAMAGE[damage]
    change(site)
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", built())
    assert message in capfd.readouterr().err


# Each leaves RECORD consistent with the installed files, as a second build that wrote them so would.
NOT_AS_BUILT = {
    "changed-module": ("evidence_wiki_core/_snapshot_qualifications.py", "import yaml", "import yaml  # other"),
    "added-module": ("evidence_wiki_core/extra.py", "", ""),
}


@pytest.mark.parametrize("damage", sorted(NOT_AS_BUILT))
def test_the_runner_refuses_files_that_record_agrees_with_but_that_were_not_built(damaged, tmp_path, capfd, damage):
    python, site = damaged
    name, old, new = NOT_AS_BUILT[damage]
    change_and_record(site, name, old, new)
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", built())
    assert f"not the ones that were built: ['{name}']" in capfd.readouterr().err


def test_the_runner_refuses_an_installation_without_a_built_file(damaged, tmp_path, capfd):
    python, _ = damaged
    more = built()
    more["files"]["evidence_wiki_core/more.py"] = "0" * 64
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", more)
    assert "not the ones that were built: ['evidence_wiki_core/more.py']" in capfd.readouterr().err


# The build wrote what the map says, so only the public module differs from the map.
WRONG_PUBLIC = {
    "another-function": ("from ._core_structured import resolve_pointer\n",
                         "from ._core_structured import verify_anchor as resolve_pointer\n",
                         "structured.resolve_pointer is not _core_structured.resolve_pointer"),
    "name-not-declared": ('    "resolve_pointer",\n', "", "structured declares"),
}


@pytest.mark.parametrize("damage", sorted(WRONG_PUBLIC))
def test_the_runner_refuses_a_public_module_that_is_not_what_the_map_says(damaged, tmp_path, capfd, damage):
    python, site = damaged
    old, new, message = WRONG_PUBLIC[damage]
    name, wrong = "evidence_wiki_core/structured.py", built()
    wrong["files"][name] = change_and_record(site, name, old, new)
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", wrong)
    assert message in capfd.readouterr().err


def test_a_runner_that_writes_no_report_is_a_refusal(monkeypatch, tmp_path):
    monkeypatch.setattr(TOOL, "run", lambda argv, *, cwd: None)
    with pytest.raises(TOOL.Refusal, match="ended without a report"):
        TOOL.run_vectors(tmp_path / "python", small_checkout(tmp_path / "checkout"), tmp_path / "use", built())


def test_the_runner_checks_the_public_names_of_the_modules_the_installation_covers(steps, monkeypatch):
    given = {}

    def run_vectors(python, root, folder, built):
        _, extra, beside = TOOL.INSTALLATIONS[int(folder.parent.name.removeprefix("use-"))]
        given[extra, beside] = built
        return reported(extra, beside)

    monkeypatch.setattr(TOOL, "run_vectors", run_vectors)
    TOOL.gate(ROOT, None)
    tree = BUILD.plan(ROOT)
    for (extra, beside), inputs in given.items():
        assert set(inputs["public"]) == set(TOOL.installation_expectation(ROOT, extra, beside)["covered"])
        assert set(inputs["files"]) == {path for path in tree if path.startswith("evidence_wiki_core/")}
    assert set(given["snapshots", None]["public"]) == set(MODULES)


def test_the_runner_refuses_a_checkout_on_its_path(damaged, tmp_path, capfd):
    python, site = damaged
    root = small_checkout(tmp_path / "checkout")
    (site / "checkout.pth").write_text(f"{root}\n", encoding="utf-8")
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, root, tmp_path / "use", built())
    assert "the checkout is importable" in capfd.readouterr().err


def test_the_runner_refuses_a_package_that_the_import_system_finds_elsewhere(damaged, tmp_path, capfd):
    python, site = damaged
    shutil.copytree(site / "evidence_wiki_core", tmp_path / "elsewhere/evidence_wiki_core")
    (site / "shadow.pth").write_text(f"import sys; sys.path.insert(0, {str(tmp_path / 'elsewhere')!r})\n",
                                     encoding="utf-8")
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", built())
    assert "would be imported from" in capfd.readouterr().err


@pytest.mark.parametrize("beside_the_runner,message", [
    ("_core_canonical.py", "_core_canonical is importable"),
    ("evidence_wiki_core/__init__.py", "was imported from"),
])
def test_the_runner_refuses_what_its_own_folder_puts_in_the_way(
        base_environment, tmp_path, capfd, beside_the_runner, message):
    target = tmp_path / "use" / beside_the_runner
    target.parent.mkdir(parents=True)
    source = ROOT / BUILD.SCRIPTS / "_core_canonical.py"
    shutil.copyfile(source, target)
    if beside_the_runner.startswith("evidence_wiki_core"):
        shutil.copyfile(source, target.parent / "_core_canonical.py")
    with pytest.raises(TOOL.Refusal, match="exited with 1"):
        TOOL.run_vectors(base_environment, small_checkout(tmp_path / "checkout"), tmp_path / "use", built())
    assert message in capfd.readouterr().err


def test_the_runner_executes_the_installed_source_and_no_stored_bytecode(damaged, tmp_path):
    python, site = damaged
    source = site / CANONICAL
    (tmp_path / "other.py").write_text("raise SystemExit('stored bytecode ran')\n", encoding="utf-8")
    # An interpreter takes unchecked hash-based bytecode without looking at the source it stands for.
    py_compile.compile(str(tmp_path / "other.py"), cfile=importlib.util.cache_from_source(str(source)),
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH, doraise=True)
    report = TOOL.run_vectors(python, small_checkout(tmp_path / "checkout"), tmp_path / "use", built())
    assert report["_core_canonical"]["ran"] and not report["_core_canonical"]["failed"]


def install_empty_engine(site: Path, version: str) -> None:
    (site / "llm_wiki_engine").mkdir()
    (site / "llm_wiki_engine/__init__.py").write_bytes(b"")
    (site / f"llm_wiki_engine-{version}.dist-info").mkdir()
    (site / f"llm_wiki_engine-{version}.dist-info/METADATA").write_text(
        f"Metadata-Version: 2.1\nName: llm-wiki-engine\nVersion: {version}\n", encoding="utf-8")


def test_the_pinned_engine_runs_what_was_recorded_with_an_earlier_one(damaged, tmp_path):
    """After the pin moves, the vectors that need the engine run, and what differs shows."""
    python, site = damaged
    install_empty_engine(site, "6.5.0")
    root = small_checkout(tmp_path / "checkout", "_packet_engine")
    replace_pin(root, "6.5.0")
    report = TOOL.run_vectors(python, root, tmp_path / "use", built())["_packet_engine"]
    assert report["ran"] == report["total"] and not report["left_out"] and report["failed"]


def replace_pin(root: Path, version: str) -> None:
    path = root / BUILD.DISTRIBUTION / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    assert f"llm-wiki-engine=={PIN}" in text
    path.write_text(text.replace(f"llm-wiki-engine=={PIN}", f"llm-wiki-engine=={version}"), encoding="utf-8")


def test_the_expectation_leaves_nothing_out_of_the_pinned_engine_whatever_was_recorded(monkeypatch):
    metadata = copy.deepcopy(METADATA)
    metadata["optional-dependencies"]["snapshots"] = [
        row.replace(PIN, "6.5.0") for row in metadata["optional-dependencies"]["snapshots"]]
    monkeypatch.setattr(TOOL, "project", lambda root: metadata)
    assert not any(row["left_out"] for row in TOOL.vector_expectation(ROOT, "snapshots", None).values())


def test_another_engine_beside_the_package_leaves_out_only_what_needs_the_pinned_one(damaged, tmp_path):
    python, site = damaged
    install_empty_engine(site, "6.4.0")
    root = small_checkout(tmp_path / "checkout", "_packet_engine")
    report = TOOL.run_vectors(python, root, tmp_path / "use", built())["_packet_engine"]
    vectors = json.loads(VECTOR_FILES["_packet_engine"].read_bytes())["vectors"]
    needing = sum(row.get("needs") == ["llm-wiki-engine"] for row in vectors)
    assert needing and report["left_out"] == {f"llm-wiki-engine 6.4.0 is installed, not the pinned {PIN}": needing}
    assert report["ran"] == len(vectors) - needing and not report["failed"]


def test_only_what_needs_an_absent_or_another_distribution_may_be_left_out():
    documents = {stem: json.loads(path.read_bytes()) for stem, path in VECTOR_FILES.items()}
    needing = {stem: sum("llm-wiki-engine" in row.get("needs", ()) for row in document["vectors"])
               for stem, document in documents.items()}
    assert {stem for stem, count in needing.items() if count} == {"_packet_engine", "_snapshot_verifier"}
    zoned = {stem for stem, document in documents.items()
             if "tzdata" in [name for name, *_ in document["capture"]["dependencies"]]}
    assert zoned == {"_core_market"}

    def left(extra, beside=None):
        return {stem: sum(row["left_out"].values())
                for stem, row in TOOL.vector_expectation(ROOT, extra, beside).items() if row["left_out"]}

    engine = {stem: count for stem, count in needing.items() if count}
    total = {stem: len(document["vectors"]) for stem, document in documents.items()}
    assert left("snapshots") == {}
    assert left("records") == left("records", ENGINE_BESIDE) == engine | {stem: total[stem] for stem in zoned}
    assert left(None) == engine | {stem: total[stem] for stem, document in documents.items()
                                   if document["capture"]["dependencies"]}
    reasons = TOOL.vector_expectation(ROOT, "records", ENGINE_BESIDE)["_packet_engine"]["left_out"]
    assert list(reasons) == [f"llm-wiki-engine 6.4.0 is installed, not the pinned {PIN}"]


def edit(stem, **changes):
    return lambda report: report[stem].update(changes)


REPORT_DAMAGE = {
    "file-not-run": (lambda report: report.pop("_core_canonical"), "not run: ['_core_canonical']"),
    "unknown-file": (lambda report: report.update(_other=dict(report["_core_canonical"])), "unknown: ['_other']"),
    "another-file": (edit("_core_canonical", sha256="0" * 64), "is not the checkout's"),
    "another-outcome": (edit("_core_canonical", failed=["x:y: differs"]), "1 vectors differ, the first: x:y"),
    "one-vector-unaccounted": (lambda report: report["_core_canonical"].update(
        ran=report["_core_canonical"]["ran"] - 1), "run and 0 left out are not"),
    "nothing-ran": (lambda report: report["_core_canonical"].update(
        ran=0, left_out={"not installed: PyYAML": report["_core_canonical"]["total"]}), "nothing ran"),
    "left-out-for-another-reason": (lambda report: report["_core_canonical"].update(
        ran=report["_core_canonical"]["ran"] - 1, left_out={"slow": 1}), "expected"),
}


@pytest.mark.parametrize("damage", sorted(REPORT_DAMAGE))
def test_a_report_that_is_not_the_whole_of_the_vectors_is_refused(damage):
    change, message = REPORT_DAMAGE[damage]
    expected, report = TOOL.vector_expectation(ROOT, "snapshots", None), reported("snapshots", None)
    assert TOOL.check_vectors(expected, report, True) == []
    change(report)
    assert any(message in problem for problem in TOOL.check_vectors(expected, report, True))


def test_an_installation_that_must_run_every_vector_may_leave_none_out():
    expected, report = TOOL.vector_expectation(ROOT, "records", None), reported("records", None)
    assert TOOL.check_vectors(expected, report, False) == []
    assert any("must run every vector" in problem for problem in TOOL.check_vectors(expected, report, True))


@pytest.mark.parametrize("skipped", ["differs", "not-run"])
def test_the_gate_fails_on_what_the_vectors_of_one_installation_show(steps, monkeypatch, tmp_path, skipped):
    def run_vectors(python, root, folder, built):
        _, extra, beside = TOOL.INSTALLATIONS[int(folder.parent.name.removeprefix("use-"))]
        report = reported(extra, beside)
        if folder.parent.name == "use-3":
            if skipped == "differs":
                report["_core_quotes"]["failed"] = ["verify_quote:x: differs"]
            else:
                del report["_core_quotes"]
        return report

    monkeypatch.setattr(TOOL, "run_vectors", run_vectors)
    with pytest.raises(TOOL.Refusal, match="the sdist with \\[snapshots\\].*(_core_quotes)"):
        TOOL.gate(ROOT, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_one_failed_installation_hides_no_problem_of_another(steps, monkeypatch, capsys):
    def run_vectors(python, root, folder, built):
        number = int(folder.parent.name.removeprefix("use-"))
        _, extra, beside = TOOL.INSTALLATIONS[number]
        if number == 0:
            raise TOOL.Refusal("the runner stopped")
        if number == 4:
            raise OSError("no space")
        report = reported(extra, beside)
        if number == 2:
            report["_core_quotes"] |= {"failed": ["verify_quote:x: differs", "verify_quote:y: differs"],
                                       "other": ["captured with PyYAML 1, running 2"]}
        return report

    monkeypatch.setattr(TOOL, "run_vectors", run_vectors)
    with pytest.raises(TOOL.Refusal) as refused:
        TOOL.gate(ROOT, None)
    said = str(refused.value)
    assert "the wheel: the runner stopped" in said and "beside it: OSError: no space" in said
    assert ("the wheel with [snapshots]: _core_quotes: 2 vectors differ, the first: verify_quote:x: differs; "
            "captured with PyYAML 1, running 2") in said
    assert ", 2 differ, the first: verify_quote:x: differs; captured with PyYAML 1" in capsys.readouterr().out


def test_every_expectation_is_computed_before_the_installations_run_side_by_side(steps, monkeypatch):
    threads = []
    def recorded(function):
        def record(*args):
            threads.append(threading.current_thread() is threading.main_thread())
            return function(*args)
        return record

    for name in ("installation_expectation", "vector_expectation"):
        monkeypatch.setattr(TOOL, name, recorded(getattr(TOOL, name)))
    TOOL.gate(ROOT, None)
    assert threads and all(threads)


def test_the_gate_prints_what_ran_and_what_was_left_out(steps, capsys):
    TOOL.gate(ROOT, None)
    printed = capsys.readouterr().out
    assert printed.count("Vectors run on ") == len(TOOL.INSTALLATIONS)
    total = len(json.loads(VECTOR_FILES["_packet_engine"].read_bytes())["vectors"])
    assert f" of {total} ran, 18 left out (llm-wiki-engine 6.4.0 is installed, not the pinned {PIN})" in printed


def test_every_shipped_script_has_recorded_outcomes_or_is_named_in_the_readme():
    TOOL.check_unfrozen(ROOT, SCRIPTS)


@pytest.mark.parametrize("damage,message", [
    ("sixth", r"missing: \['_core_quotes'\]"),
    ("stale", r"named but not so: \['_core_canonical'\]"),
    ("no-section", r"missing: \['_html_usability_profile'\]"),
    ("new-module", r"hand-written modules of the package: \['extra.py'\]"),
], ids=["sixth", "stale", "no-section", "new-module"])
def test_a_readme_that_does_not_name_exactly_the_uncovered_scripts_is_refused(tmp_path, damage, message):
    scripts = ["_core_canonical", "_core_quotes", "_html_usability_profile"]
    root = small_checkout(tmp_path)
    if damage != "sixth":
        shutil.copyfile(ROOT / TOOL.VECTORS / "_core_quotes.json", root / TOOL.VECTORS / "_core_quotes.json")
    rows = "| `_html_usability_profile` | x |\n" + ("| `_core_canonical` | x |\n" if damage == "stale" else "")
    if damage == "new-module":
        (root / BUILD.PACKAGE_FILES).mkdir(parents=True)
        for name in ("__init__.py", "extra.py"):
            (root / BUILD.PACKAGE_FILES / name).write_bytes(b"")
        rows += "`__init__.py` is named.\n"
    heading = "## Something else" if damage == "no-section" else TOOL.RECORDED_HEADING
    readme = root / BUILD.DISTRIBUTION / "README.md"
    readme.write_text(f"{heading}\n\n{rows}\n## After\n\n| `_core_quotes` | x |\n", encoding="utf-8")
    with pytest.raises(TOOL.Refusal, match=message):
        TOOL.check_unfrozen(root, scripts)


def test_a_function_of_a_sibling_resolves_to_the_submodule_of_an_installed_package(tmp_path, monkeypatch):
    package = tmp_path / "vectors_sample_package"
    package.mkdir()
    (package / "__init__.py").write_bytes(b"")
    (package / "_one.py").write_bytes(b"")
    (package / "_two.py").write_bytes(b"from . import _one\n\n\ndef work():\n    pass\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in ("", "._one", "._two"):  # so that they are gone again after the test
        monkeypatch.delitem(sys.modules, "vectors_sample_package" + name, raising=False)
    one = importlib.import_module("vectors_sample_package._one")
    found = conformance.stem_function(one, "_two", "work")
    assert found is importlib.import_module("vectors_sample_package._two").work
