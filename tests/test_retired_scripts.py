"""Upgrading removes starter scripts that no longer ship, and only shipped copies of them.

Most cases seed a current workspace with retired scripts from the committed fixture
``tests/fixtures/retired-scripts/shipped-versions.tar.xz``, so they need no git history.
The cases that create a workspace with the scripts of an older generation, extracted
with ``git archive``, and the comparison with git history skip where history is unavailable.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evidence_wiki import cli
from evidence_wiki._filesystem import os as native_os
from evidence_wiki.errors import UsageError
from evidence_wiki.host_context import HostContext
from evidence_wiki.operation_control import OperationControl
from evidence_wiki.operations_recovery import recover_upgrade
from evidence_wiki.pack_discovery import owner
from evidence_wiki.runtime_identity import require_runtime
from tests._script_loader import load_module

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "workspace-template"
INIT = load_module("init_for_retired_scripts", TEMPLATE / "scripts/init_research_workspace.py")
TOOL = load_module("sync_retired_scripts_under_test", REPO / "tools/sync_retired_scripts.py")
TABLE = INIT.retired_scripts(TEMPLATE)
VERSIONS = TOOL.read_versions(TOOL.VERSIONS.read_bytes())
# Seeded from the fixture rather than from the table, so a name missing from the table stays behind.
SHIPPED = {name: sorted(value for value, owner in VERSIONS if owner == name) for _value, name in VERSIONS}
GENERATIONS = {"93a517a": 20, "v1.1.2": 13}


def template_names():
    return {path.name for path in (TEMPLATE / "scripts").glob("*.py")}


def script_bytes(workspace):
    return {path.name: path.read_bytes() for path in sorted((workspace / "scripts").iterdir()) if path.is_file()}


def present_retired(workspace):
    return sorted(name for name in SHIPPED if (workspace / "scripts" / name).exists())


def upgrade_cli(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(["upgrade", *args])
    return int(code or 0), stdout.getvalue(), stderr.getvalue()


def seeded(tmp_path, version=0):
    """A current workspace that still holds one shipped version of every retired script."""
    workspace = tmp_path / "workspace"
    assert cli.main(["init", "--target", str(workspace), "--project-name", "Retired scripts",
                     "--project-description", "A workspace from an older generation"]) == 0
    for name, digests in SHIPPED.items():
        (workspace / "scripts" / name).write_bytes(VERSIONS[(digests[version], name)])
    return workspace


# --- The committed data, checked without git history -------------------------------------


def test_fixture_holds_exactly_every_listed_version():
    listed = {(value, name) for name, digests in TABLE.items() for value in digests}
    assert set(VERSIONS) == listed
    for (value, _name), data in VERSIONS.items():
        assert "sha256:" + hashlib.sha256(data).hexdigest() == value


def test_every_script_name_that_ever_shipped_is_current_or_retired():
    shipped = TOOL.read_names(TOOL.NAMES.read_bytes())
    current = template_names()
    assert current <= shipped, f"new scripts {sorted(current - shipped)}: run tools/sync_retired_scripts.py"
    assert shipped - current == set(TABLE), (
        f"no longer shipped but not retired: {sorted(shipped - current - set(TABLE))}; "
        "run tools/sync_retired_scripts.py")


def test_retired_table_names_no_shipped_script_and_examples_carry_it():
    assert TABLE and not {name.casefold() for name in TABLE} & {name.casefold() for name in template_names()}
    for workspace in sorted((REPO / "examples").glob("*/scripts")):
        assert (workspace / INIT.RETIRED_SCRIPTS_FILE).read_bytes() == (
            TEMPLATE / "scripts" / INIT.RETIRED_SCRIPTS_FILE).read_bytes()


def starter_with_table(tmp_path, entries):
    starter = tmp_path / "starter"
    (starter / "scripts").mkdir(parents=True)
    (starter / "scripts/query_index.py").write_bytes((TEMPLATE / "scripts/query_index.py").read_bytes())
    body = "".join(f'    "{name}": ("{value}",),\n' for name, value in entries)
    (starter / "scripts" / INIT.RETIRED_SCRIPTS_FILE).write_text("RETIRED_SCRIPTS = {\n" + body + "}\n",
                                                                  encoding="utf-8")
    return starter


def test_a_retired_name_that_matches_a_shipped_script_in_any_case_is_refused(tmp_path):
    # On a case-insensitive file system this entry is the live script, with its current digest.
    live = "sha256:" + hashlib.sha256((TEMPLATE / "scripts/query_index.py").read_bytes()).hexdigest()
    with pytest.raises(SystemExit, match="still ships: Query_index.py"):
        INIT.retired_scripts(starter_with_table(tmp_path / "case", [("Query_index.py", live)]))
    with pytest.raises(SystemExit, match="differing only in case"):
        INIT.retired_scripts(starter_with_table(tmp_path / "twice", [("old.py", live), ("Old.py", live)]))
    with pytest.raises(TOOL.CaseCollision):
        TOOL.retired_names({"Query_index.py", "query_index.py"}, {"query_index.py"})
    with pytest.raises(TOOL.CaseCollision):
        TOOL.retired_names({"old.py", "Old.py", "kept.py"}, {"kept.py"})
    assert TOOL.retired_names({"old.py", "kept.py"}, {"kept.py"}) == ["old.py"]


def test_retired_table_is_data_and_refuses_code(tmp_path):
    starter = starter_with_table(tmp_path, [])
    (starter / "scripts" / INIT.RETIRED_SCRIPTS_FILE).write_text("import os\nRETIRED_SCRIPTS = os.environ\n",
                                                                  encoding="utf-8")
    with pytest.raises(SystemExit, match="unreadable"):
        INIT.retired_scripts(starter)


def test_no_test_or_tool_depends_on_the_removed_validator_closure():
    removed = ("_packet_vendor" + "_services", "vendor_packet" + "_validator", "packet-validator" + "-spec")
    offenders = []
    for directory in ("tests", "tools"):
        for path in sorted((REPO / directory).rglob("*.py")):
            if "__pycache__" in path.parts or "fixtures" in path.parts or path == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            offenders.extend(f"{path.relative_to(REPO)}: {marker}" for marker in removed if marker in text)
    assert offenders == []


# --- Upgrade through every entry point -------------------------------------------------------


@pytest.mark.parametrize("version", [0, -1], ids=["first", "last"])
def test_cli_upgrade_removes_every_shipped_version(tmp_path, version):
    workspace = seeded(tmp_path, version)
    with pytest.raises(UsageError) as refused:
        require_runtime(workspace)
    assert refused.value.details["field"] == "host_workspace_runtime_requires_explicit_upgrade"

    code, preview, stderr = upgrade_cli("--target", str(workspace), "--dry-run")
    assert code == 0, stderr
    assert preview.count("would remove retired script: scripts/") == len(SHIPPED)
    assert present_retired(workspace) == sorted(SHIPPED)

    code, output, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    assert output.count("removed retired script: scripts/") == len(SHIPPED)
    assert {path.name for path in (workspace / "scripts").glob("*.py")} == template_names()
    require_runtime(workspace)
    owner("_caller_context").capture(workspace)
    assert f"- Removed retired scripts: {len(SHIPPED)} file(s).\n" in (workspace / "log.md").read_text()

    code, output, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0 and "no changes: workspace tooling already current" in output, stderr


def test_console_script_upgrade_removes_retired_scripts(tmp_path):
    workspace = seeded(tmp_path)
    process = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "evidence_wiki", "upgrade", "--target", str(workspace)],
        capture_output=True, text=True, check=False,
    )
    assert process.returncode == 0, process.stderr
    assert present_retired(workspace) == []
    require_runtime(workspace)


def test_fresh_workspace_upgrade_removes_nothing(tmp_path):
    workspace = tmp_path / "workspace"
    assert cli.main(["init", "--target", str(workspace), "--project-name", "Fresh", "--project-description", "New"]) == 0
    assert {path.name for path in (workspace / "scripts").glob("*.py")} == template_names()
    before = script_bytes(workspace)
    result = INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert result["removed"] == [] and result["created"] == [] and result["updated"] == []
    assert script_bytes(workspace) == before
    require_runtime(workspace)


def test_unknown_extra_scripts_keep_todays_behaviour(tmp_path):
    workspace = seeded(tmp_path)
    extras = {"my_helper.py": b"print('mine')\n", "_packet_vendor_services_local.py": b"# not a shipped name\n"}
    for name, data in extras.items():
        (workspace / "scripts" / name).write_bytes(data)
    code, _stdout, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    assert present_retired(workspace) == []
    for name, data in extras.items():
        assert (workspace / "scripts" / name).read_bytes() == data
    with pytest.raises(UsageError) as refused:
        require_runtime(workspace)
    assert refused.value.details["field"] == "host_workspace_runtime_requires_explicit_upgrade"


# --- Refusals before anything is written ------------------------------------------------------


def test_modified_retired_script_refuses_every_entry_point_and_is_kept(tmp_path):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    edited = workspace / "scripts" / name
    edited.write_bytes(edited.read_bytes() + b"# local edit\n")
    before, log = script_bytes(workspace), (workspace / "log.md").read_bytes()
    metadata = (workspace / "workspace-system.yml").read_bytes()

    for mode in (("--dry-run",), ()):
        code, _stdout, stderr = upgrade_cli("--target", str(workspace), *mode)
        assert code == 2
        assert "UPGRADE_RETIRED_SCRIPT_CONFLICT" in stderr and f"scripts/{name} (modified)" in stderr
        assert "Traceback" not in stderr
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.error_code == "UPGRADE_RETIRED_SCRIPT_CONFLICT"
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "modified"}]
    assert script_bytes(workspace) == before
    assert (workspace / "log.md").read_bytes() == log
    assert (workspace / "workspace-system.yml").read_bytes() == metadata
    assert not (workspace / ".locks/upgrade.lock").exists()

    # The stated remedy is a way out: once the edited copy is moved aside, the upgrade completes.
    kept = tmp_path / name
    edited.rename(kept)
    code, _stdout, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    require_runtime(workspace)
    assert kept.read_bytes() == before[name]


@pytest.mark.parametrize("kind", ["symlink", "directory"])
def test_linked_or_directory_retired_path_is_refused_and_nothing_behind_it_is_touched(tmp_path, kind):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    shipped_bytes = path.read_bytes()
    path.unlink()
    outside = tmp_path / "outside"
    outside.mkdir()
    behind = outside / name
    # Even shipped bytes behind the link must not make the link removable.
    behind.write_bytes(shipped_bytes)
    if kind == "symlink":
        path.symlink_to(behind)
    else:
        path.mkdir()
        (path / "inner.py").write_bytes(shipped_bytes)
    before = script_bytes(workspace)
    code, _stdout, stderr = upgrade_cli("--target", str(workspace))
    assert code == 2 and "UPGRADE_RETIRED_SCRIPT_CONFLICT" in stderr and f"scripts/{name} ({kind})" in stderr
    assert behind.read_bytes() == shipped_bytes
    assert script_bytes(workspace) == before
    if kind == "symlink":
        assert path.is_symlink() and os.readlink(path) == str(behind)
    else:
        assert (path / "inner.py").read_bytes() == shipped_bytes


def test_hard_linked_retired_script_is_refused_and_both_names_kept(tmp_path):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    other = tmp_path / "other-name.py"
    os.link(path, other)
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "hard_link"}]
    assert path.read_bytes() == other.read_bytes() and os.stat(path).st_nlink == 2
    assert present_retired(workspace) == sorted(SHIPPED)


# --- Between planning and removal ---------------------------------------------------------------


def between_phases(monkeypatch, action):
    """Run ``action(workspace, removals)`` after the retired scripts are planned and before any is removed."""
    planned = INIT.plan_retired_scripts

    def hooked(starter_root, target, paths, *, dry_run):
        removals = planned(starter_root, target, paths, dry_run=dry_run)
        action(target, removals)
        return removals

    monkeypatch.setattr(INIT, "plan_retired_scripts", hooked)


def test_a_script_edited_after_planning_is_refused_and_kept(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[5]
    edited = workspace / "scripts" / name
    between_phases(monkeypatch, lambda target, removals: edited.write_bytes(edited.read_bytes() + b"# late edit\n"))
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "changed"}]
    assert edited.read_bytes().endswith(b"# late edit\n")
    assert present_retired(workspace) == sorted(SHIPPED)[5:]


def test_a_script_hard_linked_after_planning_is_refused_and_kept(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    other = tmp_path / "late-link.py"
    between_phases(monkeypatch, lambda target, removals: os.link(path, other))
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "changed"}]
    assert path.exists() and os.stat(other).st_nlink == 2


def test_a_script_already_gone_at_removal_is_not_counted(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    gone = workspace / "scripts" / sorted(SHIPPED)[0]
    between_phases(monkeypatch, lambda target, removals: gone.unlink())
    result = INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert result["removed"] == [f"scripts/{name}" for name in sorted(SHIPPED)[1:]]
    assert f"- Removed retired scripts: {len(SHIPPED) - 1} file(s).\n" in (workspace / "log.md").read_text()
    require_runtime(workspace)


def test_a_script_replaced_while_it_is_checked_is_refused_and_kept(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    namespace = INIT.remove_file.__globals__
    digest = namespace["file_digest"]
    replaced = []

    def replace_then_digest(data):
        if not replaced:
            # The same bytes under a new inode, after they were read and before the closing identity check.
            spare = path.with_name(".spare")
            spare.write_bytes(data)
            os.replace(spare, path)
            replaced.append(os.stat(path).st_ino)
        return digest(data)

    monkeypatch.setitem(namespace, "file_digest", replace_then_digest)
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "changed"}]
    assert os.stat(path).st_ino == replaced[0]


def test_a_script_swapped_for_a_link_while_it_is_opened_is_refused_and_the_link_kept(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    elsewhere = tmp_path / "elsewhere.py"
    elsewhere.write_bytes(path.read_bytes())
    namespace = INIT.remove_file.__globals__

    class SwapToLink:
        """The platform's os, except that the leaf is replaced by a link just before it is opened."""

        def __init__(self, real):
            self.real, self.swapped = real, False

        def __getattr__(self, attribute):
            return getattr(self.real, attribute)

        @property
        def supports_dir_fd(self):
            return set(self.real.supports_dir_fd) | {self.open}

        def open(self, file, flags, mode=0o777, *, dir_fd=None):
            if file == name and dir_fd is not None and not self.swapped:
                self.swapped = True
                self.real.unlink(file, dir_fd=dir_fd)
                self.real.symlink(str(elsewhere), file, dir_fd=dir_fd)
            return self.real.open(file, flags, mode, dir_fd=dir_fd)

    monkeypatch.setitem(namespace, "os", SwapToLink(namespace["os"]))
    with pytest.raises(INIT.UpgradeRefusedError) as refused:
        INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert refused.value.details["paths"] == [{"path": f"scripts/{name}", "reason": "changed"}]
    assert path.is_symlink() and elsewhere.read_bytes() == VERSIONS[(SHIPPED[name][0], name)]


def test_remove_file_removes_only_the_expected_regular_file(tmp_path):
    root = tmp_path / "root"
    (root / "scripts").mkdir(parents=True)
    path = root / "scripts/old.py"
    path.write_bytes(b"shipped\n")
    shipped = "sha256:" + hashlib.sha256(b"shipped\n").hexdigest()
    with pytest.raises(INIT.EvidenceInvalid, match="normalized_destination_conflict"):
        INIT.remove_file(root, "scripts/old.py", "sha256:" + "0" * 64)
    os.link(path, tmp_path / "twin.py")
    with pytest.raises(INIT.EvidenceInvalid, match="unsafe_normalized_destination"):
        INIT.remove_file(root, "scripts/old.py", shipped)
    (tmp_path / "twin.py").unlink()
    assert path.read_bytes() == b"shipped\n"
    assert INIT.remove_file(root, "scripts/old.py", shipped) is True and not path.exists()
    assert INIT.remove_file(root, "scripts/old.py", shipped) is False
    assert INIT.remove_file(root, "missing/old.py", shipped) is False
    path.symlink_to(tmp_path / "twin-target")
    with pytest.raises(INIT.EvidenceInvalid, match="unsafe_normalized_destination"):
        INIT.remove_file(root, "scripts/old.py", shipped)
    assert path.is_symlink()


def test_interrupted_removal_is_completed_by_rerunning_the_upgrade(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    original = INIT.remove_file
    calls = []

    def interrupted(root, relative, expected):
        calls.append(relative)
        if len(calls) == 6:
            raise INIT.EvidenceInvalid("usage_materialization_failed") from OSError(5, "Input/output error")
        return original(root, relative, expected)

    log = (workspace / "log.md").read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(INIT, "remove_file", interrupted)
        with pytest.raises(INIT.UpgradeWriteError):
            INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    remaining = present_retired(workspace)
    assert len(remaining) == len(SHIPPED) - 5
    assert (workspace / "log.md").read_bytes() == log
    assert not (workspace / ".locks/upgrade.lock").exists()

    result = INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert result["removed"] == [f"scripts/{name}" for name in remaining]
    assert present_retired(workspace) == []
    require_runtime(workspace)


# --- The journaled host recovery --------------------------------------------------------------


def host(tmp_path, workspace):
    private = tmp_path / "control"
    native_os.mkdir(private, mode=0o700)
    context = HostContext((workspace,), {"operations.recover_upgrade"}, "operations-host", (workspace,),
                          mutation_control_directory=private)
    digest = owner("_usage_materialization").file_digest
    # The host approves the generation it deployed: the current state of every managed file,
    # absent ones included. Retired scripts need no approval; their shipped digests suffice.
    predecessors = {}
    for path in INIT.iter_managed_files(TEMPLATE, "scripts"):
        relative = path.relative_to(TEMPLATE).as_posix()
        deployed = workspace / relative
        predecessors[relative] = digest(deployed.read_bytes()) if deployed.exists() else None
    for name in ("log.md", "workspace-system.yml"):
        predecessors[name] = digest((workspace / name).read_bytes())
    clock = OperationControl(deadline_utc=(datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat(),
                             timeout_seconds=120)
    return context, predecessors, clock


def interrupt_recovery_after(monkeypatch, removals):
    initializer = owner("init_research_workspace")
    original = initializer.remove_file
    calls = []

    def interrupted(root, relative, expected):
        calls.append(relative)
        if len(calls) == removals + 1:
            raise OSError("Interrupted removal")
        return original(root, relative, expected)

    monkeypatch.setattr(initializer, "remove_file", interrupted)


def test_journaled_recovery_removes_retired_scripts_and_resumes_after_interruption(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    context, predecessors, clock = host(tmp_path, workspace)
    with monkeypatch.context() as patch:
        interrupt_recovery_after(patch, 3)
        first = recover_upgrade(workspace, context=context, request_id="retire", predecessors=predecessors,
                                operation_control=clock)
    assert first["status"] == "partial", first
    assert len(present_retired(workspace)) == len(SHIPPED) - 3
    second = recover_upgrade(workspace, context=context, request_id="retire", predecessors=predecessors,
                             operation_control=clock)
    assert second["status"] == "applied" and second["plan_sha256"] == first["plan_sha256"], second
    assert present_retired(workspace) == []
    assert f"- Removed retired scripts: {len(SHIPPED)} file(s).\n" in (workspace / "log.md").read_text()
    require_runtime(workspace)
    owner("_caller_context").capture(workspace)
    clock.close()


def test_journaled_recovery_checks_every_removal_before_resuming(tmp_path, monkeypatch):
    workspace = seeded(tmp_path)
    context, predecessors, clock = host(tmp_path, workspace)
    with monkeypatch.context() as patch:
        interrupt_recovery_after(patch, 3)
        first = recover_upgrade(workspace, context=context, request_id="checked", predecessors=predecessors,
                                operation_control=clock)
    assert first["status"] == "partial", first
    remaining = present_retired(workspace)
    edited = workspace / "scripts" / remaining[-1]
    edited.write_bytes(edited.read_bytes() + b"# edited between attempts\n")
    log = (workspace / "log.md").read_bytes()
    second = recover_upgrade(workspace, context=context, request_id="checked", predecessors=predecessors,
                             operation_control=clock)
    assert second["status"] == "blocked_external" and second["reason"] == "unexplained_workspace_edit", second
    # Refused before the first removal of the attempt: nothing else moved.
    assert present_retired(workspace) == remaining
    assert edited.read_bytes().endswith(b"# edited between attempts\n")
    assert (workspace / "log.md").read_bytes() == log
    clock.close()


@pytest.mark.parametrize("kind", ["modified", "directory"])
def test_journaled_recovery_refuses_an_unremovable_retired_script(tmp_path, kind):
    workspace = seeded(tmp_path)
    name = sorted(SHIPPED)[0]
    path = workspace / "scripts" / name
    original = path.read_bytes()
    if kind == "modified":
        path.write_bytes(original + b"# local edit\n")
    else:
        path.unlink()
        path.mkdir()
        (path / "inner.py").write_bytes(b"# kept\n")
    context, predecessors, clock = host(tmp_path, workspace)
    before = script_bytes(workspace)
    result = recover_upgrade(workspace, context=context, request_id="refused", predecessors=predecessors,
                             operation_control=clock)
    assert result["status"] == "blocked_external" and result["reason"] == "upgrade_preflight_refused", result
    assert script_bytes(workspace) == before
    assert path.is_dir() if kind == "directory" else path.read_bytes() == original + b"# local edit\n"
    # The same host approval succeeds once the shipped bytes are back, so the retired path was the refusal.
    shutil.rmtree(path) if kind == "directory" else path.unlink()
    path.write_bytes(original)
    result = recover_upgrade(workspace, context=context, request_id="restored", predecessors=predecessors,
                             operation_control=clock)
    assert result["status"] == "applied", result
    assert present_retired(workspace) == []
    clock.close()


def test_recovery_plan_accepts_only_removals_the_shipped_digests_authorize(tmp_path):
    target = tmp_path / "bare"
    target.mkdir()
    managed = [path.relative_to(TEMPLATE).as_posix() for path in INIT.iter_managed_files(TEMPLATE, "scripts")]
    rows = [{"path": path, "before": None, "after": "sha256:" + "0" * 64, "inline": None} for path in managed]
    plan = {"schema_version": "workspace-upgrade-recovery/v1", "generation": {}, "paths": ["scripts"],
            "config_sha256": "sha256:" + "1" * 64, "rows": rows, "created": managed, "updated": [],
            "starter_version": None, "max_attempts": 1, "predecessors": dict.fromkeys(managed),
            "deadline_utc": "2099-01-01T00:00:00+00:00"}
    INIT._validate_upgrade_recovery(plan, None, starter_root=TEMPLATE, target=target, paths=["scripts"])
    name, digests = sorted(TABLE.items())[0]
    removal = {"path": f"scripts/{name}", "before": sorted(digests)[0], "after": None, "inline": None}
    INIT._validate_upgrade_recovery({**plan, "rows": [*rows, removal]}, None, starter_root=TEMPLATE, target=target,
                                    paths=["scripts"])
    for forged in ({**removal, "before": "sha256:" + "2" * 64}, {**removal, "path": "scripts/query_index.py"},
                   {**removal, "path": "docs/" + name}):
        with pytest.raises(ValueError):
            INIT._validate_upgrade_recovery({**plan, "rows": [*rows, forged]}, None, starter_root=TEMPLATE,
                                            target=target, paths=["scripts"])


# --- With git history: real older generations and the derivation itself ------------------------


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=False)


def history_available(revision: str) -> bool:
    try:
        top = git("rev-parse", "--show-toplevel")
    except OSError:
        return False
    return (top.returncode == 0 and Path(top.stdout.decode().strip()).resolve() == REPO
            and git("cat-file", "-e", revision + "^{commit}").returncode == 0)


@pytest.fixture(scope="module")
def generations(tmp_path_factory):
    """One workspace per older generation, created by that generation's own initializer."""
    created = {}
    for revision in GENERATIONS:
        if not history_available(revision):
            continue
        base = tmp_path_factory.mktemp("generation-" + revision.replace(".", "-"))
        archive = git("archive", "--format=tar", revision, "workspace-template")
        assert archive.returncode == 0, archive.stderr
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as bundle:
            bundle.extractall(base / "starter", filter="data")
        scripts = base / "starter/workspace-template/scripts"
        workspace = base / "workspace"
        process = subprocess.run(  # noqa: S603
            [sys.executable, "-B", str(scripts / "init_research_workspace.py"), "--target", str(workspace),
             "--project-name", "Previous generation", "--project-description", "Created by older scripts"],
            capture_output=True, text=True, check=False,
        )
        assert process.returncode == 0, process.stderr
        created[revision] = workspace
    return created


@pytest.mark.parametrize("revision", sorted(GENERATIONS))
def test_upgrade_of_a_workspace_created_by_an_older_generation(generations, tmp_path, revision):
    if revision not in generations:
        pytest.skip(f"git history with {revision} is unavailable")
    workspace = tmp_path / "workspace"
    shutil.copytree(generations[revision], workspace, symlinks=True)
    assert len(present_retired(workspace)) == GENERATIONS[revision]
    code, output, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    assert output.count("removed retired script: scripts/") == GENERATIONS[revision]
    assert {path.name for path in (workspace / "scripts").glob("*.py")} == template_names()
    require_runtime(workspace)
    owner("_caller_context").capture(workspace)


def test_committed_retirement_data_matches_git_history():
    try:
        table, names, files = TOOL.derive("HEAD")
    except TOOL.HistoryUnavailable as error:
        pytest.skip(f"git history is unavailable: {error}")
    assert {name: frozenset(values) for name, values in table.items()} == TABLE
    assert TOOL.OUTPUT.read_bytes() == TOOL.render(table)
    assert TOOL.NAMES.read_bytes() == TOOL.render_names(names)
    assert VERSIONS == files
    for revision, count in GENERATIONS.items():
        listing = git("ls-tree", "--name-only", revision, "workspace-template/scripts/")
        if listing.returncode != 0:
            continue
        for line in listing.stdout.decode().splitlines():
            name = line.rpartition("/")[2]
            if name in table:
                shipped = git("show", f"{revision}:{line}").stdout
                assert "sha256:" + hashlib.sha256(shipped).hexdigest() in table[name], (revision, name)
                count -= 1
        assert count == 0, revision
