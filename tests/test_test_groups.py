"""The grouped suite gate retains failures and its complete execution inventory."""

import ast
import json
import os
import shutil
import signal
import time
from pathlib import Path

import pytest

from tests._script_loader import load_module
from tests.test_coverage_report import REPORT as REPORTER

ROOT = Path(__file__).resolve().parents[1]
GROUPS = load_module("test_groups_tool", ROOT / "tools/run_test_groups.py")


@pytest.mark.parametrize("kind,units,accepted", [
    ("ascii", 1023, True), ("ascii", 1024, True), ("ascii", 1025, False),
    ("unicode", 1024, True), ("unicode", 1025, False),
    ("named", 120000, True), ("automatic", 40000, False), ("multiple", 1025, False),
], ids=["below", "at", "above", "unicode-at", "unicode-above", "named-payload", "automatic-payload", "many"])
def test_collection_id_guard(tmp_path, kind, units, accepted):
    root, output = tmp_path / "repo", tmp_path / "evidence"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    (root / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ndisable_test_id_escaping_and_forfeit_all_rights_to_community_support = true\n')
    prefix = "tests/test_case.py::test_case["
    identifier_units = units - len(prefix) - 1
    identifier = ("\U0001f642" * (identifier_units // 2) + "x" * (identifier_units % 2)
                  if kind == "unicode" else "x" * identifier_units)
    if kind in {"named", "automatic"}:
        parameter = "@pytest.mark.parametrize('data', ['x' * " + str(units) + "]"
        parameter += ", ids=['large'])" if kind == "named" else ")"
        signature = "data"
    else:
        identifiers = [identifier + str(i) for i in range(8)] if kind == "multiple" else [identifier]
        parameter = "@pytest.mark.parametrize('data', " + repr(list(range(len(identifiers)))) + ", ids=" + repr(identifiers) + ")"
        signature = "data"
    (root / "tests/test_case.py").write_text(
        "import pytest\nfrom pathlib import Path\n" + parameter + "\n"
        + f"def test_case({signature}):\n"
        + "    Path('executed').write_text('yes')\n", encoding="utf-8")
    code = GROUPS.main(["--root", str(root), "--output", str(output)])
    report = json.loads((output / "manifest.json").read_text())
    assert (code == 0) is accepted
    assert (root / "executed").exists() is accepted
    if accepted:
        observed = report["groups"][0]["result"]
        assert observed["collected"] == observed["executed"]
        assert observed["collected"] == report["collection"]["result"]["collected"]
        if kind == "named":
            assert observed["collected"] == [prefix + "large]"]
    else:
        assert report["status"] == "failed" and report["groups"] == []
        assert report["collection"]["result"]["executed"] == []
        log = (output / "collection.log").read_text()
        assert "Use short explicit parameter IDs" in log
        assert "1024 UTF-16 units" in log
        assert len(log) < 2000
        if kind == "multiple":
            assert "8 test IDs" in log and log.count("UTF-16 units") == 6


def test_groups_preserve_order_and_keep_large_modules_intact():
    nodes = ["a.py::a", "a.py::b", "b.py::c", "c.py::d", "c.py::e", "c.py::f"]
    result = GROUPS.groups(nodes, 2)
    assert result == [nodes[:2], nodes[2:3], nodes[3:]]
    assert [node for group in result for node in group] == nodes


def test_isolated_modules_form_their_own_groups_in_collection_order(monkeypatch):
    monkeypatch.setattr(GROUPS, "ISOLATED_MODULES", frozenset({"b.py", "d.py"}))
    nodes = ["a.py::a", "b.py::b", "b.py::c", "c.py::d", "d.py::e", "e.py::f", "e.py::g"]
    result = GROUPS.groups(nodes, 4)
    assert result == [nodes[:1], nodes[1:3], nodes[3:4], nodes[4:5], nodes[5:]]
    assert [node for group in result for node in group] == nodes


def test_each_case_of_an_isolated_test_forms_its_own_group_and_its_module_stays_together(monkeypatch):
    monkeypatch.setattr(GROUPS, "ISOLATED_TESTS", frozenset({"b.py::long", "c.py::Class::long"}))
    nodes = ["a.py::a", "b.py::x", "b.py::long[1]", "b.py::long[a::b[2]]", "b.py::longer", "c.py::Class::long", "c.py::Class::y", "d.py::z"]
    result = GROUPS.groups(nodes, 48)
    assert result == [["a.py::a", "b.py::x", "b.py::longer"], [nodes[2]], [nodes[3]], [nodes[5]], ["c.py::Class::y", "d.py::z"]]
    assert sorted(node for group in result for node in group) == sorted(nodes)


def test_only_the_groups_of_solo_tests_run_alone(monkeypatch):
    monkeypatch.setattr(GROUPS, "SOLO_MODULES", frozenset({"a.py"}))
    monkeypatch.setattr(GROUPS, "SOLO_TESTS", frozenset({"b.py::long"}))
    assert GROUPS.is_solo(["z.py::t", "a.py::t"]) and GROUPS.is_solo(["b.py::long[1]"])
    assert not GROUPS.is_solo(["b.py::longer", "b.py::short"])


def test_isolated_and_solo_tests_exist_and_a_solo_test_never_takes_its_module_along():
    assert GROUPS.SOLO_TESTS <= GROUPS.ISOLATED_TESTS
    for name in GROUPS.ISOLATED_TESTS:
        module, function = name.split("::")
        tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
        assert any(isinstance(node, ast.FunctionDef) and node.name == function for node in tree.body), name


def test_every_isolated_module_is_a_collected_test_module():
    assert GROUPS.ISOLATED_MODULES
    for name in GROUPS.ISOLATED_MODULES:
        assert (ROOT / name).is_file() and Path(name).name.startswith("test_"), name


def test_every_solo_module_is_a_collected_test_module():
    assert GROUPS.SOLO_MODULES
    for name in GROUPS.SOLO_MODULES:
        assert (ROOT / name).is_file() and Path(name).name.startswith("test_"), name


def measured(root, modules, per_test=1.0):
    path = root / GROUPS.DURATIONS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": "suite-durations/v1", "unmeasured_test_seconds": per_test,
                                "modules": modules}), encoding="utf-8")


@pytest.mark.parametrize("assignment", GROUPS.ASSIGNMENTS)
@pytest.mark.parametrize("count", [1, 2, 3, 7])
def test_every_group_belongs_to_exactly_one_shard(tmp_path, assignment, count):
    planned = [[f"tests/test_{index}.py::test"] for index in range(7)]
    measured(tmp_path, {f"tests/test_{index}.py": 0 if index % 2 else index * 10 for index in range(6)})
    shards = GROUPS.assign(tmp_path, planned, count, assignment)
    assert len(shards) == count and all(shards) and all(shard == sorted(shard) for shard in shards)
    assert sorted(number for shard in shards for number in shard) == list(range(1, 8))
    assert GROUPS.assign(tmp_path, planned, count, assignment) == shards


def test_round_robin_remains_the_default_order_and_needs_no_measurement(tmp_path):
    planned = [[f"{name}.py::test"] for name in "abcde"]
    assert GROUPS.assign(tmp_path, planned, 2, "round-robin") == [[1, 3, 5], [2, 4]]
    with pytest.raises(ValueError, match="unknown shard assignment"):
        GROUPS.assign(tmp_path, planned, 2, "random")


def test_balanced_shards_separate_the_long_groups_and_count_new_tests(tmp_path):
    planned = [["a.py::t"], ["b.py::t"], ["c.py::t"], ["new.py::t1", "new.py::t2", "d.py::t"]]
    measured(tmp_path, {"a.py": 100, "b.py": 1, "c.py": 90, "d.py": 4, "deleted.py": 1000}, per_test=3)
    assert GROUPS.group_seconds(tmp_path, planned) == [100, 1, 90, 10]
    # Round-robin would give both long groups to the first shard.
    assert GROUPS.assign(tmp_path, planned, 2, "balanced") == [[1, 2], [3, 4]]


def test_an_isolated_case_counts_with_its_own_time(tmp_path, monkeypatch):
    monkeypatch.setattr(GROUPS, "ISOLATED_TESTS", frozenset({"a.py::long"}))
    measured(tmp_path, {"a.py": 5, "a.py::long[1]": 300}, per_test=2)
    assert GROUPS.group_seconds(tmp_path, [["a.py::t", "a.py::u"], ["a.py::long[1]"], ["a.py::long[new]"]]) == [5, 300, 2]


def test_a_solo_group_weighs_for_the_workers_it_idles(tmp_path, monkeypatch):
    planned = [["a.py::t"], ["solo.py::t"], ["c.py::t"], ["d.py::t"]]
    measured(tmp_path, {"a.py": 60, "solo.py": 50, "c.py": 30, "d.py": 20})
    assert GROUPS.assign(tmp_path, planned, 2, "balanced") == [[1, 4], [2, 3]]
    monkeypatch.setattr(GROUPS, "SOLO_MODULES", frozenset({"solo.py"}))
    assert GROUPS.assign(tmp_path, planned, 2, "balanced") == [[2], [1, 3, 4]]


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "10", None])
def test_balancing_refuses_unusable_durations(tmp_path, value):
    measured(tmp_path, {"a.py": value})
    with pytest.raises(ValueError, match="finite"):
        GROUPS.assign(tmp_path, [["a.py::t"]], 1, "balanced")


def test_committed_durations_plan_the_real_suite():
    document = json.loads((ROOT / GROUPS.DURATIONS).read_text(encoding="utf-8"))
    assert set(document) == {"schema_version", "unmeasured_test_seconds", "modules"}
    assert document["unmeasured_test_seconds"] > 0 and document["modules"]
    planned = [[name + "::test"] for name in sorted(document["modules"])]
    assert sum(map(len, GROUPS.assign(ROOT, planned, 5, "balanced"))) == len(planned)


def parallel_repo(tmp_path, modules):
    root = tmp_path / "repo"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    for name, source in modules.items():
        (root / f"tests/test_{name}.py").write_text(source, encoding="utf-8")
    return root


# Each case enters, then waits until every expected neighbour has entered as well.
MEETING = """import time
from pathlib import Path
ROOM = Path(__file__).parents[1]
def test_meet():
    (ROOM / "entered-{name}").touch()
    deadline = time.monotonic() + 60
    while not all((ROOM / f"entered-{{other}}").exists() for other in {others!r}):
        assert time.monotonic() < deadline, "no group ran beside this one"
        time.sleep(0.01)
"""


def test_workers_run_groups_side_by_side_and_keep_results_in_order(tmp_path):
    root = parallel_repo(tmp_path, {
        "a": MEETING.format(name="a", others=["b"]), "b": MEETING.format(name="b", others=["a"]),
        "c": "def test_failure():\n    assert False, 'a real failure'\n", "d": "def test_after():\n    pass\n"})
    output = tmp_path / "evidence"
    assert GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--workers", "2"]) == 1
    report = json.loads((output / "manifest.json").read_text())
    assert report["status"] == "failed" and report["workers"] == 2 and report["sources_unchanged"]
    assert [row["label"] for row in report["groups"]] == ["group-001", "group-002", "group-003", "group-004"]
    assert [row["exit_code"] for row in report["groups"]] == [0, 0, 1, 0]
    assert all(row["selection_matches"] and row["execution_complete"] for row in report["groups"])


# Each case records its temporary paths and the shared parent of every worker's tree, then waits
# until its neighbour has recorded too, so the two groups are known to overlap.
PLACED = """import json, os, tempfile, time
from pathlib import Path
ROOM = Path(__file__).parents[1]
def test_placed(tmp_path):
    parent = os.stat(Path(tempfile.gettempdir()).parents[1])
    (ROOM / "placed-{name}.json").write_text(json.dumps({{
        "tmp_path": str(tmp_path), "temp": tempfile.gettempdir(),
        "parent": [parent.st_ino, parent.st_nlink, parent.st_mtime_ns, parent.st_ctime_ns]}}))
    deadline = time.monotonic() + 60
    while not (ROOM / "placed-{other}.json").exists():
        assert time.monotonic() < deadline, "no group ran beside this one"
        time.sleep(0.01)
"""


def test_each_worker_keeps_its_own_temporary_tree_for_the_whole_run(tmp_path):
    """A group's start or end must not change any ancestor of a path its neighbour is opening."""
    pairs = (("a", "b"), ("b", "a"), ("c", "d"), ("d", "c"))
    root = parallel_repo(tmp_path, {name: PLACED.format(name=name, other=other) for name, other in pairs})
    output = tmp_path / "evidence"
    assert GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--workers", "2"]) == 0
    report = json.loads((output / "manifest.json").read_text())
    slots = [Path(slot) for slot in report["temp_slots"]]
    parent = slots[0].parent
    assert [slot.name for slot in slots] == ["1", "2"] and {slot.parent for slot in slots} == {parent}
    assert parent == parent.resolve() and parent.name.startswith("evidence-wiki-groups-")
    assert not parent.exists()
    placed = {name: json.loads((root / f"placed-{name}.json").read_text()) for name, _ in pairs}
    used = {}
    for name, record in placed.items():
        slot = Path(record["temp"]).parent
        assert slot in slots and Path(record["temp"]) == slot / "tmp"
        assert Path(record["tmp_path"]).parent == slot / "run"
        used[name] = slot
    assert used["a"] != used["b"] and used["c"] != used["d"]
    # Later groups started after the first records were taken; the parent never changed.
    assert len({tuple(record["parent"]) for record in placed.values()}) == 1
    assert all(f"--basetemp={used[name] / 'run'}" in row["command"]
               for name, row in zip("abcd", report["groups"], strict=True))


def test_a_solo_group_never_has_a_neighbour(tmp_path, monkeypatch):
    """Spans cover each whole process; unequal lengths leave one running when another ends."""
    monkeypatch.setattr(GROUPS, "SOLO_MODULES", frozenset({"tests/test_b.py"}))
    body = "import time\ndef test_presence():\n    time.sleep({seconds})\n"
    root = parallel_repo(tmp_path, {"a": body.format(seconds=0), "b": body.format(seconds=0), "c": body.format(seconds=3)})
    spans, actual = {}, GROUPS.run

    def timed(root, output, label, *arguments, **options):
        started = time.monotonic()
        try:
            return actual(root, output, label, *arguments, **options)
        finally:
            spans[label] = (started, time.monotonic())

    monkeypatch.setattr(GROUPS, "run", timed)
    output = tmp_path / "evidence"
    assert GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--workers", "3"]) == 0
    started, ended = spans["group-002"]
    assert all(end <= started or start >= ended for start, end in (spans["group-001"], spans["group-003"]))
    report = json.loads((output / "manifest.json").read_text())
    assert [row["label"] for row in report["groups"]] == ["group-001", "group-002", "group-003"]


def test_parallel_groups_keep_their_own_limit(tmp_path):
    root = parallel_repo(tmp_path, {"held": "import time\ndef test_held():\n    time.sleep(120)\n",
                                    "quick": "def test_quick():\n    pass\n"})
    output = tmp_path / "evidence"
    assert GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--workers", "2",
                        "--timeout", "10"]) == 1
    held, quick = json.loads((output / "manifest.json").read_text())["groups"]
    assert held["exit_code"] == 124 and 10 <= held["seconds"] < 10 + GROUPS.TIMEOUT_GRACE
    assert held["timeout_cleanup"]["survivors"] == [] and not held["execution_complete"]
    assert quick["exit_code"] == 0 and quick["execution_complete"] and "timeout_cleanup" not in quick


def test_interrupting_parallel_groups_stops_every_process_and_claims_no_pass(tmp_path, monkeypatch):
    """The interrupt reaches the main thread only; the other group's owner must still stop its tree."""
    held = ("import os, time\nfrom pathlib import Path\ndef test_held():\n"
            "    (Path(__file__).parents[1] / 'pid-{name}').write_text(str(os.getpid()))\n    time.sleep(300)\n")
    root = parallel_repo(tmp_path, {"a": held.format(name="a"), "b": held.format(name="b"), "c": held.format(name="c")})
    output = tmp_path / "evidence"
    pids = []

    def interrupted(_pending):
        deadline = time.monotonic() + 60
        files = [root / "pid-a", root / "pid-b"]
        while not all(path.exists() and path.read_text() for path in files):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        pids.extend(int(path.read_text()) for path in files)
        raise KeyboardInterrupt

    monkeypatch.setattr(GROUPS, "as_completed", interrupted)
    started = time.monotonic()
    assert GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--workers", "2"]) == 130
    assert time.monotonic() - started < 120
    assert len(pids) == 2 and not (root / "pid-c").exists()
    for pid in pids:
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    assert json.loads((output / "manifest.json").read_text())["status"] == "interrupted"


@pytest.mark.parametrize("workers", ["0", "-1"])
def test_worker_count_must_be_positive(tmp_path, workers):
    with pytest.raises(SystemExit):
        GROUPS.main(["--output", str(tmp_path / "evidence"), "--workers", workers])
    assert not (tmp_path / "evidence").exists()


def test_source_identity_includes_frozen_data_and_ignores_interpreter_caches(tmp_path):
    fixture = tmp_path / "tests/fixtures/cases.json"
    fixture.parent.mkdir(parents=True)
    fixture.write_text('{"expected": false}')
    before = GROUPS.source_identity(tmp_path)
    fixture.write_text('{"expected": true}')
    after = GROUPS.source_identity(tmp_path)
    assert before != after and "tests/fixtures/cases.json" in after
    cache = tmp_path / "tests/__pycache__/generated.pyc"
    cache.parent.mkdir()
    cache.write_bytes(b"cache")
    assert GROUPS.source_identity(tmp_path) == after


def test_failed_test_remains_failed_with_coverage_and_diagnostics(tmp_path, monkeypatch):
    root, output = tmp_path / "repo", tmp_path / "evidence"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    script = root / "workspace-template/scripts/example.py"
    script.parent.mkdir(parents=True)
    script.write_text("value = 1\n")
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    (root / "pyproject.toml").write_text('[tool.coverage.run]\nbranch = true\nparallel = true\n')
    (root / "tests/test_failure.py").write_text(
        'import runpy\nfrom pathlib import Path\n'
        'def test_measured_failure():\n'
        '    runpy.run_path(str(Path(__file__).parents[1] / "workspace-template/scripts/example.py"))\n'
        '    assert False, "intentional behavior failure"\n')
    (root / "tests/test_success.py").write_text('def test_success():\n    assert 1 + 1 == 2\n')
    monkeypatch.delenv("COVERAGE_PROCESS_START", raising=False)
    monkeypatch.delenv("COVERAGE_FILE", raising=False)
    snapshot = REPORTER.source_snapshot(root)
    code = GROUPS.main(["--root", str(root), "--output", str(output), "--coverage", "--group-size", "1"])
    assert code == 1
    report = json.loads((output / "manifest.json").read_text())
    assert report["status"] == "failed" and report["sources_unchanged"]
    assert len(report["groups"]) == 2
    assert [row["exit_code"] for row in report["groups"]] == [1, 0]
    assert all(row["selection_matches"] and row["execution_complete"] for row in report["groups"])
    assert "intentional behavior failure" in Path(report["groups"][0]["log"]).read_text()
    assert all(row["result"]["memory"]["scope"] for row in report["groups"])
    coverage = REPORTER.generate_reports(root, root / ".coverage", tmp_path / "coverage", snapshot)
    assert coverage["status"] == "reported"
    assert code == 1 and report["status"] == "failed"


def test_timeout_retains_the_active_case_and_prior_failure(tmp_path):
    root, output = tmp_path / "repo", tmp_path / "evidence"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    output.mkdir()
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    (root / "tests/test_interrupted.py").write_text(
        'import time\n'
        'def test_failure():\n'
        '    assert False, "retained failure before timeout"\n'
        'def test_waiting():\n'
        '    time.sleep(60)\n')
    result = GROUPS.run(root, output, "interrupted", ["tests"], timeout=10)
    assert result["exit_code"] == 124 and "missing_record" in result
    rows = [json.loads(line) for line in (output / "interrupted.progress.jsonl").read_text().splitlines()]
    failures = [row for row in rows if row.get("outcome") == "failed"]
    assert "retained failure before timeout" in failures[0]["failure"]
    assert [row for row in rows if row["event"] == "started"][-1]["nodeid"].endswith("::test_waiting")
    assert not any(row["phase"] == "call" for row in rows
                   if row["event"] == "report" and row["nodeid"].endswith("::test_waiting"))


def process_row(ppid, pgid, start="s", state="S"):
    return {"state": state, "ppid": ppid, "pgid": pgid, "start": start, "command": "python"}


def test_live_tree_follows_links_but_not_recycled_or_exited_processes():
    tracked = {10: process_row(1, 1)}
    table = {
        10: process_row(1, 1),
        11: process_row(10, 11),  # Detached child, still linked by its parent.
        12: process_row(11, 12),  # Nested session under the detached child.
        13: process_row(1, 11),  # Orphan that keeps the group of a tracked leader.
        14: process_row(11, 14, state="Z"),  # Exited but unreaped: holds no resources.
        20: process_row(1, 20),  # Unrelated.
        21: process_row(20, 20),  # Unrelated member of an unrelated group.
        22: process_row(1, 1),  # Shares only the group of pytest's parent.
    }
    assert set(GROUPS.live_tree(table, tracked)) == {10, 11, 12, 13}
    # The leader exits and its group ID stays reserved by the orphan.
    del table[11], table[12]
    assert set(GROUPS.live_tree(table, tracked)) == {10, 13}
    # A recycled PID is a new process, as are its children and group.
    recycled = {10: process_row(1, 1), 11: process_row(1, 11, start="later"), 30: process_row(11, 11)}
    assert set(GROUPS.live_tree(recycled, tracked)) == {10}


@pytest.mark.skipif(os.name != "posix", reason="The process table is read on POSIX only.")
def test_process_table_reports_this_process_stably():
    first, second = GROUPS.process_table(), GROUPS.process_table()
    row = first[os.getpid()]
    assert (row["ppid"], row["pgid"]) == (os.getppid(), os.getpgid(0))
    assert row["start"] and row["command"]
    assert second[os.getpid()]["start"] == row["start"]
    assert not row["state"].startswith("Z")


HOLDER_SOURCE = """
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[1]
HOLDER = ("import os,subprocess,sys,time\\n"
          "os.write(os.open(sys.argv[1],os.O_WRONLY),(str(os.getpid())+chr(10)).encode())\\n"
          "if sys.argv[2:]:\\n"
          "    subprocess.Popen([sys.executable,'-c',sys.argv[2],sys.argv[1]],start_new_session=True)\\n"
          "time.sleep(300)\\n")


def start_detached_tree():
    return subprocess.Popen([sys.executable, "-c", HOLDER, str(ROOT / "holders"), HOLDER],
                            start_new_session=True, stdin=subprocess.DEVNULL)


def wait_for_limit():
    time.sleep(300)
"""


def timed_out_repo(tmp_path, body):
    root = tmp_path / "repo"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    (root / "tests/test_held.py").write_text(HOLDER_SOURCE + body, encoding="utf-8")
    os.mkfifo(root / "holders")
    return root, os.open(root / "holders", os.O_RDONLY | os.O_NONBLOCK)


def holders_after_run(reader):
    """End-of-file needs every write end closed, which only process exit does for a holder."""
    data, closed = b"", False
    deadline = time.monotonic() + 10
    while not closed and time.monotonic() < deadline:
        try:
            chunk = os.read(reader, 4096)
        except BlockingIOError:
            time.sleep(0.05)
            continue
        data += chunk
        closed = not chunk
    os.close(reader)
    pids = [int(value) for value in data.split()]
    if not closed:
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    return pids, closed


@pytest.mark.skipif(os.name != "posix", reason="Detached sessions and named pipes require POSIX.")
def test_timeout_unwinds_fixtures_and_removes_orphaned_detached_descendants(tmp_path):
    """Cleanup stops its direct child only, so a nested session outlives pytest as an orphan."""
    root, reader = timed_out_repo(tmp_path, """
def test_held():
    child = start_detached_tree()
    try:
        wait_for_limit()
    finally:
        os.killpg(child.pid, signal.SIGTERM)
        (ROOT / "cleanup-ran").write_text("yes")
""")
    (root / "tests/test_later.py").write_text("def test_later():\n    pass\n", encoding="utf-8")
    output = tmp_path / "evidence"
    code = GROUPS.main(["--root", str(root), "--output", str(output), "--group-size", "1", "--timeout", "10"])
    pids, closed = holders_after_run(reader)
    assert len(pids) == 2
    assert closed, "a detached descendant outlived the timed-out group"
    assert (root / "cleanup-ran").read_text() == "yes"
    report = json.loads((output / "manifest.json").read_text())
    assert code == 1 and report["status"] == "failed"
    row, later = report["groups"]
    assert later["exit_code"] == 0 and later["execution_complete"] and "timeout_cleanup" not in later
    assert set(row) == {"label", "command", "exit_code", "seconds", "log", "record", "missing_record",
                        "selection_matches", "execution_complete", "timeout_cleanup"}
    assert row["exit_code"] == 124
    assert not row["selection_matches"] and not row["execution_complete"]
    assert not Path(row["record"]).exists()
    cleanup = row["timeout_cleanup"]
    assert cleanup["exited_in_grace"] and cleanup["survivors"] == []
    assert [entry["pid"] for entry in cleanup["forced"]] == [pids[1]]


@pytest.mark.skipif(os.name != "posix", reason="Detached sessions and named pipes require POSIX.")
def test_timeout_kills_the_detached_tree_when_pytest_refuses_to_unwind(tmp_path):
    root, reader = timed_out_repo(tmp_path, """
def test_held():
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    start_detached_tree()
    wait_for_limit()
""")
    output = tmp_path / "evidence"
    output.mkdir()
    row = GROUPS.run(root, output, "refused", ["tests"], timeout=10, grace=1)
    pids, closed = holders_after_run(reader)
    assert len(pids) == 2
    assert closed, "a detached descendant outlived the forced stop"
    assert row["exit_code"] == 124 and "missing_record" in row
    cleanup = row["timeout_cleanup"]
    assert not cleanup["exited_in_grace"] and cleanup["survivors"] == []
    assert set(pids) < {entry["pid"] for entry in cleanup["forced"]}
    assert row["seconds"] < 10 + 1 + 2 * GROUPS.KILL_CONFIRMATION


@pytest.mark.skipif(os.name != "posix", reason="Forked children require POSIX.")
def test_forked_child_keeps_default_termination(tmp_path):
    root = tmp_path / "repo"
    (root / "tools").mkdir(parents=True)
    (root / "tests").mkdir()
    output = tmp_path / "evidence"
    output.mkdir()
    shutil.copyfile(ROOT / "tools/_suite_plugin.py", root / "tools/_suite_plugin.py")
    (root / "tests/test_forked.py").write_text(
        "import os, signal, time\n"
        "def test_forked():\n"
        "    # The signal comes right before the sleep in many of these children, and none may miss it.\n"
        "    for _ in range(200):\n"
        "        reader, writer = os.pipe()\n"
        "        pid = os.fork()\n"
        "        if pid == 0:\n"
        "            os.write(writer, b'ready')\n"
        "            time.sleep(60)\n"
        "            os._exit(0)\n"
        "        os.read(reader, 5)\n"
        "        os.kill(pid, signal.SIGTERM)\n"
        "        status = os.waitpid(pid, 0)[1]\n"
        "        assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGTERM\n"
        "        os.close(reader)\n"
        "        os.close(writer)\n", encoding="utf-8")
    row = GROUPS.run(root, output, "forked", ["tests"], timeout=60)
    assert row["exit_code"] == 0, Path(row["log"]).read_text()
    assert row["result"]["executed"] == ["tests/test_forked.py::test_forked"]
