"""Canonical reporting stays usable after temporary executed sources disappear."""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from coverage import CoverageData

import tools.run_test_groups as GROUPS
from tests._script_loader import load_module

ROOT = Path(__file__).parents[1]
REPORT = load_module("canonical_coverage_report", ROOT / "tools/coverage_report.py")
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
RUN_ID = "77"


def dataset(root):
    script = root / "workspace-template/scripts/worker.py"
    unused = root / "src/evidence_wiki/unused.py"
    helper = root / "temporary/scripts/helper.py"
    copy = root / "temporary/scripts/worker.py"
    for path in (script, unused, helper, copy):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def choose(value):\n    if value:\n        return 1\n    return 0\n")
    data = CoverageData(basename=str(root / ".coverage.good"))
    data.add_arcs({str(script): [(-1, 1), (1, -1), (-1, 2), (2, 3), (3, -1)],
                   str(copy): [(-1, 2), (2, 4), (4, -1)], str(helper): [(-1, 1), (1, -1)]})
    data.write()
    helper.unlink()
    copy.unlink()
    (root / ".coverage.invalid").write_bytes(b"invalid SQLite data")
    return script, unused


def test_generates_text_xml_html_with_fixed_denominators_and_retains_original_shards(tmp_path):
    script, unused = dataset(tmp_path)
    snapshot = REPORT.source_snapshot(tmp_path)
    before = {p.name: p.read_bytes() for p in tmp_path.glob(".coverage.*")}
    output = tmp_path / "reports"
    manifest = REPORT.generate_reports(tmp_path, tmp_path / ".coverage", output, snapshot)
    assert manifest["status"] == "reported"
    assert manifest["excluded_shards"] == 1
    for entry in manifest["shards"]:
        assert hashlib.sha256((output / entry["preserved"]).read_bytes()).hexdigest() == entry["sha256"]
        if entry["status"] == "excluded":
            assert entry["reason"]
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob(".coverage.*")}
    for view in ("direct", "with-copy-aliases"):
        for relative in ("coverage.txt", "coverage.xml", "html/index.html"):
            assert (output / view / relative).stat().st_size > 0
        report = json.loads((output / view / "coverage.json").read_text())
        assert len(report["files"]) == 2
        missing = next(value for path, value in report["files"].items() if path.endswith("unused.py"))
        assert missing["summary"]["covered_lines"] == 0
        assert missing["summary"]["num_statements"] == 4
    direct, aliases = (manifest["reports"][view] for view in ("direct", "with-copy-aliases"))
    assert direct["num_statements"] == aliases["num_statements"] == 8
    assert direct["num_branches"] == aliases["num_branches"] == 4
    assert aliases["covered_branches"] > direct["covered_branches"]
    assert any("execution-time copy identity" in limit for limit in manifest["limits"])


def test_source_drift_fails_after_preserving_shards(tmp_path):
    script, _ = dataset(tmp_path)
    snapshot = REPORT.source_snapshot(tmp_path)
    script.write_text("changed = True\n")
    with pytest.raises(ValueError, match="sources changed"):
        REPORT.generate_reports(tmp_path, tmp_path / ".coverage", tmp_path / "reports", snapshot)
    manifest = json.loads((tmp_path / "reports/manifest.json").read_text())
    assert manifest["status"] == "failed"
    assert len(manifest["shards"]) == 2


def test_no_valid_shards_does_not_manufacture_a_report(tmp_path):
    dataset(tmp_path)
    (tmp_path / ".coverage.good").unlink()
    with pytest.raises(ValueError, match="no readable branch shards"):
        REPORT.generate_reports(tmp_path, tmp_path / ".coverage", tmp_path / "reports", REPORT.source_snapshot(tmp_path))
    manifest = json.loads((tmp_path / "reports/manifest.json").read_text())
    assert manifest["reports"] == {}
    assert manifest["shards"][0]["status"] == "excluded"


# Line numbers below name these statements.
WORKER = """import sys

def choose(value):
    if value:
        return 1
    return 0

def copied():
    return 2

choose(sys.argv[1] == "yes")
if sys.argv[1] == "copy":
    copied()
"""
YES, NO, COPIED = 5, 6, 9
SCRIPT_TEST = """import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "workspace-template/scripts/worker.py"

def test_script(tmp_path):
    subprocess.run([sys.executable, str(SCRIPT), "{argument}"], check=True)
{copy}"""
COPY_RUN = """    (tmp_path / "scripts").mkdir()
    copy = shutil.copy(SCRIPT, tmp_path / "scripts/worker.py")
    subprocess.run([sys.executable, str(copy), "copy"], check=True)
"""


@pytest.fixture(scope="module")
def sharded_run(tmp_path_factory):
    """Two shards of one suite run, each in a checkout of its own, and a third checkout that combines them."""
    base = tmp_path_factory.mktemp("sharded")
    origin = base / "origin"
    for directory in ("tools", "tests", "workspace-template/scripts"):
        (origin / directory).mkdir(parents=True)
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", origin / "tools/_suite_plugin.py")
    (origin / GROUPS.DURATIONS).write_text('{"unmeasured_test_seconds": 1, "modules": {}}')
    (origin / "pyproject.toml").write_text(
        '[tool.coverage.run]\nbranch = true\nparallel = true\npatch = ["subprocess"]\n')
    (origin / "workspace-template/scripts/worker.py").write_text(WORKER)
    (origin / "tests/test_yes.py").write_text(SCRIPT_TEST.format(argument="yes", copy=""))
    (origin / "tests/test_no.py").write_text(SCRIPT_TEST.format(argument="no", copy=COPY_RUN))
    git = ["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@invalid"]
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "base"]):
        subprocess.run([*git, *command], check=True)
    checkout = Path(shutil.copytree(origin, base / "combine"))
    parts = base / "parts"
    with pytest.MonkeyPatch.context() as patch:
        for name in ("COVERAGE_PROCESS_CONFIG", "COVERAGE_PROCESS_START", "COVERAGE_FILE", "COVERAGE_RCFILE"):
            patch.delenv(name, raising=False)
        for name, value in (("GITHUB_RUN_ID", RUN_ID), ("RUNNER_OS", "Linux"), ("RUNNER_ARCH", "X64"),
                            ("EVIDENCE_WIKI_EXPECTED_PYTHON", platform.python_version())):
            patch.setenv(name, value)
        for index in (1, 2):
            machine = Path(shutil.copytree(origin, base / f"machine-{index}"))
            REPORT.write_json(machine / REPORT.SOURCE_MANIFEST, REPORT.source_snapshot(machine))
            assert GROUPS.main(["--root", str(machine), "--output", str(machine / "suite-evidence"), "--coverage",
                                "--group-size", "1", "--assignment", "balanced", "--shard-count", "2",
                                "--shard-index", str(index)]) == 0
            part = parts / f"coverage-shard-{index}"
            shutil.copytree(machine / "suite-evidence", part / "suite-evidence")
            for path in (machine / REPORT.SOURCE_MANIFEST, *machine.glob(".coverage.*")):
                shutil.copy(path, part)
    return checkout, parts


def combine(checkout, parts, output, **changes):
    options = {"shard_count": 2, "run_id": RUN_ID, "platforms": [f"Linux/X64/{PYTHON}"], "group_size": 1,
               "python_patches": {f"Linux/X64/{PYTHON}": platform.python_version()}, "assignment": "balanced"}
    return REPORT.combine_reports(checkout, parts, output, **options | changes)


def command_line(checkout, parts, output):
    return ["combine", "--root", str(checkout), "--parts", str(parts), "--output", str(output), "--shard-count", "2",
            "--run-id", RUN_ID, "--group-size", "1", "--assignment", "balanced", "--platform", f"Linux/X64/{PYTHON}",
            "--python-patch", f"Linux/X64/{PYTHON}={platform.python_version()}"]


def missing_lines(output, view):
    files = json.loads((output / view / "coverage.json").read_text())["files"]
    return set(next(value for path, value in files.items() if path.endswith("worker.py"))["missing_lines"])


def test_shards_that_ran_apart_give_one_complete_report_with_their_subprocess_data(sharded_run, tmp_path, capsys):
    checkout, parts = sharded_run
    manifest = combine(checkout, parts, tmp_path / "report")
    assert manifest["status"] == "reported" and manifest["incomplete"] == []
    assert manifest["suite_verification"][f"Linux/X64/{PYTHON}"]["shards"] == 2
    assert [row["index"] for row in manifest["suite_shards"]] == [1, 2]
    assert all(row["readable_data_files"] and row["suite_status"] == "passed" for row in manifest["suite_shards"])
    # Each branch ran in another shard, in a subprocess; only the copy ran the copied function.
    assert not {YES, NO} & missing_lines(tmp_path / "report", "direct")
    assert COPIED in missing_lines(tmp_path / "report", "direct")
    assert not missing_lines(tmp_path / "report", "with-copy-aliases")
    assert not (tmp_path / "report/direct/coverage.txt").read_text().startswith("INCOMPLETE")
    assert REPORT.main(command_line(checkout, parts, tmp_path / "again")) == 0
    printed = capsys.readouterr().out
    assert "Coverage report: reported" in printed and "with-copy-aliases:" in printed


def test_a_missing_shard_is_named_and_the_report_does_not_look_complete(sharded_run, tmp_path, capsys):
    checkout, parts = sharded_run
    partial = Path(shutil.copytree(parts, tmp_path / "parts"))
    shutil.rmtree(partial / "coverage-shard-2")
    assert REPORT.main(command_line(checkout, partial, tmp_path / "report")) == 1
    assert "- suite shard 2 is missing" in capsys.readouterr().out
    manifest = json.loads((tmp_path / "report/manifest.json").read_text())
    assert manifest["status"] == "incomplete" and "suite shard 2 is missing" in manifest["incomplete"]
    assert not (tmp_path / "report/direct").exists() and not (tmp_path / "report/with-copy-aliases").exists()
    for view in ("incomplete-direct", "incomplete-with-copy-aliases"):
        assert (tmp_path / "report" / view / "coverage.txt").read_text().startswith("INCOMPLETE")
        assert "INCOMPLETE coverage report" in (tmp_path / "report" / view / "html/index.html").read_text()


def fail_the_tests(part):
    record = json.loads((part / "suite-evidence/manifest.json").read_text())
    record["status"], record["groups"][0]["exit_code"] = "failed", 1
    (part / "suite-evidence/manifest.json").write_text(json.dumps(record))


def measure_other_sources(part):
    snapshot = json.loads((part / REPORT.SOURCE_MANIFEST).read_text())
    snapshot["sources"] = {path: "0" * 64 for path in snapshot["sources"]}
    (part / REPORT.SOURCE_MANIFEST).write_text(json.dumps(snapshot))


def lose_the_data(part):
    for path in part.glob(".coverage.*"):
        path.unlink()


def lose_the_suite_record(part):
    shutil.rmtree(part / "suite-evidence")


def skip_a_group(part):
    record = json.loads((part / "suite-evidence/manifest.json").read_text())
    record["groups"] = []
    (part / "suite-evidence/manifest.json").write_text(json.dumps(record))


@pytest.mark.parametrize("damage,reason,credited", [
    (fail_the_tests, "suite shard 2: its tests did not pass (status failed; failed: group-", True),
    (measure_other_sources, "suite shard 2: it did not measure this commit and these sources", False),
    (lose_the_data, "suite shard 2: it left no readable branch data", False),
    (lose_the_suite_record, "suite shard 2 is missing", False),
    (skip_a_group, "suite verification failed: ValueError: Linux/X64/", True),
])
def test_a_shard_that_does_not_count_leaves_the_report_incomplete(sharded_run, tmp_path, damage, reason, credited):
    checkout, parts = sharded_run
    damaged = Path(shutil.copytree(parts, tmp_path / "parts"))
    damage(damaged / "coverage-shard-2")
    manifest = combine(checkout, damaged, tmp_path / "report")
    assert manifest["status"] == "incomplete"
    assert any(found.startswith(reason) for found in manifest["incomplete"]), manifest["incomplete"]
    included = {entry["suite_shard"] for entry in manifest["shards"] if entry["status"] == "included"}
    assert included == ({1, 2} if credited else {1})
    assert (tmp_path / "report/incomplete-direct/coverage.txt").read_text().startswith("INCOMPLETE")


def test_another_run_or_shard_plan_and_a_repeated_part_are_refused(sharded_run, tmp_path):
    checkout, parts = sharded_run
    assert any("suite verification failed" in found
               for found in combine(checkout, parts, tmp_path / "run", run_id="78")["incomplete"])
    planned = combine(checkout, parts, tmp_path / "plan", shard_count=3)["incomplete"]
    assert "suite shard 3 is missing" in planned
    assert "suite shard 1: it was planned as one of 2 shards" in planned
    doubled = Path(shutil.copytree(parts, tmp_path / "parts"))
    shutil.copytree(doubled / "coverage-shard-1", doubled / "again")
    assert "suite shard 1 has more than one part" in combine(checkout, doubled, tmp_path / "doubled")["incomplete"]


def test_an_unreadable_data_file_is_kept_without_credit_as_in_a_single_run(sharded_run, tmp_path):
    checkout, parts = sharded_run
    damaged = Path(shutil.copytree(parts, tmp_path / "parts"))
    (damaged / "coverage-shard-2/.coverage.broken").write_bytes(b"invalid SQLite data")
    manifest = combine(checkout, damaged, tmp_path / "report")
    assert manifest["status"] == "reported" and manifest["excluded_shards"] == 1
    refused = next(entry for entry in manifest["shards"] if entry["status"] == "excluded")
    assert refused["reason"] and (tmp_path / "report" / refused["preserved"]).read_bytes() == b"invalid SQLite data"


def test_no_shard_at_all_fails_and_names_every_missing_one(sharded_run, tmp_path, capsys):
    checkout, _ = sharded_run
    assert REPORT.main(command_line(checkout, tmp_path / "parts", tmp_path / "report")) == 1
    assert "suite shard 1 is missing; suite shard 2 is missing" in capsys.readouterr().err
    manifest = json.loads((tmp_path / "report/manifest.json").read_text())
    assert manifest["status"] == "failed" and manifest["reports"] == {}
