"""The gate of the ``evidence-wiki-core`` distribution refuses what it must before anything is published.

Installing the extras needs a package index, so the complete gate runs in CI and not here. These
tests run each of its checks: the release identity against a real repository, the archive checks
against damaged archives, and the probe against an installed wheel and against a small package.
"""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

import evidence_wiki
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
@pytest.fixture
def steps(archives, monkeypatch):
    """The gate with its build, twine and installations replaced, recording what it installs."""
    record = []

    def build_twice(root, scratch, version):
        return tuple(Path(shutil.copyfile(path, scratch / path.name)) for path in archives)

    def install(artifact, extra, directory):
        record.append(("install", artifact.name, extra, artifact.read_bytes()))
        return directory / "bin" / "python"

    monkeypatch.setattr(TOOL, "build_twice", build_twice)
    monkeypatch.setattr(TOOL, "run", lambda argv, *, cwd: record.append(("run", argv[1:4])))
    monkeypatch.setattr(TOOL, "install", install)
    monkeypatch.setattr(TOOL, "exercise", lambda python, expectation, scratch: record.append(("probe", expectation)))
    return record


def test_the_gate_installs_every_combination_and_keeps_the_bytes_it_installed(steps, archives, tmp_path):
    digests = TOOL.gate(ROOT, tmp_path / "out")
    assert steps[0] == ("run", ["-m", "twine", "check"])
    installed = [row[1:3] for row in steps if row[0] == "install"]
    assert installed == [(WHEEL, None), (WHEEL, "records"), (WHEEL, "snapshots"), (SDIST, "snapshots")]
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == sorted((WHEEL, SDIST)) == sorted(digests)
    for row in (row for row in steps if row[0] == "install"):
        assert (tmp_path / "out" / row[1]).read_bytes() == row[3]
    probes = [row[1] for row in steps if row[0] == "probe"]
    assert [len(probe["covered"]) < len(MODULES) for probe in probes] == [True, True, False, False]
    assert all({"snapshot", "trust", "market", "packet"} <= set(probe) for probe in probes)


@pytest.mark.parametrize("failing", ["build_twice", "check_archives", "run", "install", "exercise"])
def test_a_gate_that_fails_keeps_nothing(steps, monkeypatch, tmp_path, failing):
    def fail(*args, **kwargs):
        raise TOOL.Refusal(failing)

    monkeypatch.setattr(TOOL, failing, fail)
    with pytest.raises(TOOL.Refusal):
        TOOL.gate(ROOT, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_gate_refuses_an_archive_that_changed_after_it_was_inspected(steps, monkeypatch, tmp_path):
    def install(artifact, extra, directory):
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
def test_twine_must_accept_both_archives_without_a_warning(archives, tmp_path, monkeypatch, kind):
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


def test_each_installation_is_expected_to_hold_what_its_extra_declares():
    extras = (None, *METADATA["optional-dependencies"])
    by_extra = {extra: TOOL.installation_expectation(ROOT, extra) for extra in extras}
    assert set(METADATA["optional-dependencies"]) == {extra for _, extra in TOOL.INSTALLATIONS if extra}
    assert ("wheel", None) in TOOL.INSTALLATIONS and ("sdist", "snapshots") in TOOL.INSTALLATIONS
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


def test_the_probe_refuses_a_module_from_another_folder(small_environment, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/alpha.py").write_text(SMALL_PACKAGE["evidence_wiki_core/alpha.py"], encoding="utf-8",
                                                 newline="\n")
    package = SMALL_PACKAGE["evidence_wiki_core/__init__.py"]
    moved = package + f"__path__.insert(0, {str(tmp_path / 'elsewhere')!r})\n"
    result = probe_small_package(small_environment, tmp_path, files={"evidence_wiki_core/__init__.py": moved})
    assert result.returncode == 1 and "alpha was imported from" in result.stderr, result.stderr
