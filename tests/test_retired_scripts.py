"""Upgrading removes starter scripts that no longer ship, and only shipped copies of them.

Previous-generation workspaces are created by the scripts of that generation, extracted
from git with ``git archive``; the suite skips them where history is unavailable.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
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
GENERATIONS = {"93a517a": 20, "v1.1.2": 13}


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
    """One workspace per previous generation, created by that generation's own initializer."""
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
        created[revision] = (workspace, {path.name for path in scripts.glob("*.py")})
    return created


def previous(generations, tmp_path, revision="93a517a"):
    if revision not in generations:
        pytest.skip(f"git history with {revision} is unavailable")
    source, shipped = generations[revision]
    workspace = tmp_path / "workspace"
    shutil.copytree(source, workspace, symlinks=True)
    return workspace, shipped


def template_names():
    return {path.name for path in (TEMPLATE / "scripts").glob("*.py")}


def script_bytes(workspace):
    return {path.name: path.read_bytes() for path in sorted((workspace / "scripts").iterdir()) if path.is_file()}


def upgrade_cli(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(["upgrade", *args])
    return int(code or 0), stdout.getvalue(), stderr.getvalue()


def retired_in(workspace, shipped):
    """Names the old generation shipped that the current template does not, still present."""
    return sorted((shipped - template_names()) & {path.name for path in (workspace / "scripts").glob("*.py")})


@pytest.mark.parametrize("revision", sorted(GENERATIONS))
def test_cli_upgrade_of_a_previous_generation_removes_every_retired_script(generations, tmp_path, revision):
    workspace, shipped = previous(generations, tmp_path, revision)
    # The premise holds by construction of the old workspace, not by this change.
    assert len(retired_in(workspace, shipped)) == GENERATIONS[revision]
    with pytest.raises(UsageError) as refused:
        require_runtime(workspace)
    assert refused.value.details["field"] == "host_workspace_runtime_requires_explicit_upgrade"

    code, preview, stderr = upgrade_cli("--target", str(workspace), "--dry-run")
    assert code == 0, stderr
    assert preview.count("would remove retired script: scripts/") == GENERATIONS[revision]
    assert len(retired_in(workspace, shipped)) == GENERATIONS[revision]

    code, output, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    assert output.count("removed retired script: scripts/") == GENERATIONS[revision]
    assert {path.name for path in (workspace / "scripts").glob("*.py")} == template_names()
    require_runtime(workspace)
    owner("_caller_context").capture(workspace)
    assert f"- Removed retired scripts: {GENERATIONS[revision]} file(s).\n" in (workspace / "log.md").read_text()

    code, output, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0 and "no changes: workspace tooling already current" in output, stderr


def test_console_script_upgrade_removes_retired_scripts(generations, tmp_path):
    workspace, shipped = previous(generations, tmp_path)
    process = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "evidence_wiki", "upgrade", "--target", str(workspace)],
        capture_output=True, text=True, check=False,
    )
    assert process.returncode == 0, process.stderr
    assert retired_in(workspace, shipped) == []
    require_runtime(workspace)


def test_modified_retired_script_refuses_every_entry_point_and_is_kept(generations, tmp_path):
    workspace, shipped = previous(generations, tmp_path)
    name = retired_in(workspace, shipped)[0]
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
def test_linked_or_directory_retired_path_is_refused_and_nothing_behind_it_is_touched(generations, tmp_path, kind):
    workspace, shipped = previous(generations, tmp_path)
    name = retired_in(workspace, shipped)[0]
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


def test_unknown_extra_scripts_keep_todays_behaviour(generations, tmp_path):
    workspace, shipped = previous(generations, tmp_path)
    extras = {"my_helper.py": b"print('mine')\n", "_packet_vendor_services_local.py": b"# not a shipped name\n"}
    for name, data in extras.items():
        (workspace / "scripts" / name).write_bytes(data)
    code, _stdout, stderr = upgrade_cli("--target", str(workspace))
    assert code == 0, stderr
    assert retired_in(workspace, shipped) == []
    for name, data in extras.items():
        assert (workspace / "scripts" / name).read_bytes() == data
    with pytest.raises(UsageError) as refused:
        require_runtime(workspace)
    assert refused.value.details["field"] == "host_workspace_runtime_requires_explicit_upgrade"


def test_interrupted_removal_is_completed_by_rerunning_the_upgrade(generations, tmp_path, monkeypatch):
    workspace, shipped = previous(generations, tmp_path)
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
    remaining = retired_in(workspace, shipped)
    assert len(remaining) == GENERATIONS["93a517a"] - 5
    assert (workspace / "log.md").read_bytes() == log
    assert not (workspace / ".locks/upgrade.lock").exists()

    result = INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert result["removed"] == [f"scripts/{name}" for name in remaining]
    assert retired_in(workspace, shipped) == []
    require_runtime(workspace)


def host(tmp_path, workspace):
    private = tmp_path / "control"
    native_os.mkdir(private, mode=0o700)
    context = HostContext((workspace,), {"operations.recover_upgrade"}, "operations-host", (workspace,),
                          mutation_control_directory=private)
    digest = owner("_usage_materialization").file_digest
    # The host approves the previous generation it deployed: the current state of every managed
    # file, absent ones included. Retired scripts need no approval; their shipped digests suffice.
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


def test_journaled_recovery_removes_retired_scripts_and_resumes_after_interruption(generations, tmp_path, monkeypatch):
    workspace, shipped = previous(generations, tmp_path)
    context, predecessors, clock = host(tmp_path, workspace)
    initializer = owner("init_research_workspace")
    original = initializer.remove_file
    calls = []

    def interrupted(root, relative, expected):
        calls.append(relative)
        if len(calls) == 4:
            raise OSError("Interrupted removal")
        return original(root, relative, expected)

    with monkeypatch.context() as patch:
        patch.setattr(initializer, "remove_file", interrupted)
        first = recover_upgrade(workspace, context=context, request_id="retire", predecessors=predecessors,
                                operation_control=clock)
    assert first["status"] == "partial", first
    assert len(retired_in(workspace, shipped)) == GENERATIONS["93a517a"] - 3
    second = recover_upgrade(workspace, context=context, request_id="retire", predecessors=predecessors,
                             operation_control=clock)
    assert second["status"] == "applied" and second["plan_sha256"] == first["plan_sha256"], second
    assert retired_in(workspace, shipped) == []
    assert "- Removed retired scripts: 20 file(s).\n" in (workspace / "log.md").read_text()
    require_runtime(workspace)
    owner("_caller_context").capture(workspace)
    clock.close()


@pytest.mark.parametrize("kind", ["modified", "directory"])
def test_journaled_recovery_refuses_an_unremovable_retired_script(generations, tmp_path, kind):
    workspace, shipped = previous(generations, tmp_path)
    name = retired_in(workspace, shipped)[0]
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
    assert retired_in(workspace, shipped) == []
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
    name, digests = sorted(INIT.retired_scripts(TEMPLATE).items())[0]
    shipped = sorted(digests)[0]
    removal = {"path": f"scripts/{name}", "before": shipped, "after": None, "inline": None}
    INIT._validate_upgrade_recovery({**plan, "rows": [*rows, removal]}, None, starter_root=TEMPLATE, target=target,
                                    paths=["scripts"])
    for forged in ({**removal, "before": "sha256:" + "2" * 64}, {**removal, "path": "scripts/query_index.py"},
                   {**removal, "path": "docs/" + name}):
        with pytest.raises(ValueError):
            INIT._validate_upgrade_recovery({**plan, "rows": [*rows, forged]}, None, starter_root=TEMPLATE,
                                            target=target, paths=["scripts"])


def test_fresh_workspace_upgrade_removes_nothing(tmp_path):
    workspace = tmp_path / "workspace"
    assert cli.main(["init", "--target", str(workspace), "--project-name", "Fresh", "--project-description", "New"]) == 0
    assert {path.name for path in (workspace / "scripts").glob("*.py")} == template_names()
    before = script_bytes(workspace)
    result = INIT.upgrade_workspace(TEMPLATE, workspace, ["scripts"], False)
    assert result["removed"] == [] and result["created"] == [] and result["updated"] == []
    assert script_bytes(workspace) == before
    require_runtime(workspace)


def test_retired_table_names_no_shipped_script_and_is_read_without_import():
    table = INIT.retired_scripts(TEMPLATE)
    assert table and not set(table) & template_names()
    assert all(len(digests) >= 1 for digests in table.values())
    for workspace in sorted((REPO / "examples").glob("*/scripts")):
        assert (workspace / INIT.RETIRED_SCRIPTS_FILE).read_bytes() == (
            TEMPLATE / "scripts" / INIT.RETIRED_SCRIPTS_FILE).read_bytes()


def test_retired_table_refuses_to_retire_a_script_the_starter_ships(tmp_path):
    starter = tmp_path / "starter"
    (starter / "scripts").mkdir(parents=True)
    (starter / "scripts/kept.py").write_text("")
    (starter / "scripts" / INIT.RETIRED_SCRIPTS_FILE).write_text(
        'RETIRED_SCRIPTS = {"kept.py": ("sha256:' + "a" * 64 + '",)}\n')
    with pytest.raises(SystemExit, match="still ships"):
        INIT.retired_scripts(starter)
    (starter / "scripts" / INIT.RETIRED_SCRIPTS_FILE).write_text("import os\nRETIRED_SCRIPTS = os.environ\n")
    with pytest.raises(SystemExit, match="unreadable"):
        INIT.retired_scripts(starter)


def load_sync_tool():
    spec = importlib.util.spec_from_file_location("sync_retired_scripts_under_test", REPO / "tools/sync_retired_scripts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_retired_table_matches_git_history():
    tool = load_sync_tool()
    try:
        expected = tool.expected_table("HEAD")
    except tool.HistoryUnavailable as error:
        pytest.skip(f"git history is unavailable: {error}")
    assert {name: frozenset(values) for name, values in expected.items()} == INIT.retired_scripts(TEMPLATE)
    assert tool.OUTPUT.read_bytes() == tool.render(expected)
    for revision, count in GENERATIONS.items():
        listing = git("ls-tree", "--name-only", revision, "workspace-template/scripts/")
        if listing.returncode != 0:
            continue
        for line in listing.stdout.decode().splitlines():
            name = line.rpartition("/")[2]
            if name in expected:
                shipped = git("show", f"{revision}:{line}").stdout
                assert "sha256:" + hashlib.sha256(shipped).hexdigest() in expected[name], (revision, name)
                count -= 1
        assert count == 0, revision


def test_no_test_or_tool_depends_on_the_removed_validator_closure():
    removed = ("_packet_vendor" + "_services", "vendor_packet" + "_validator", "packet-validator" + "-spec")
    offenders = []
    for directory in ("tests", "tools"):
        for path in sorted((REPO / directory).rglob("*.py")):
            if "__pycache__" in path.parts or path == Path(__file__).resolve():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            offenders.extend(f"{path.relative_to(REPO)}: {marker}" for marker in removed if marker in text)
    assert offenders == []
