"""Measured durations come only from complete, passed shards and keep the slowest platform's median."""

import json

import pytest

from tools.measure_suite_durations import main

NODES = ["tests/test_a.py::one", "tests/test_a.py::two", "tests/test_b.py::one"]


def run_directory(root, seconds, *, system="Linux", status="passed"):
    """One run of one shard; every test reports a setup and a call phase."""
    root.mkdir(parents=True)
    (root / "manifest.json").write_text(json.dumps({
        "status": status, "runtime": {"system": system}, "groups": [{"label": "group-001"}],
        "collection": {"result": {"collected": NODES}}}), encoding="utf-8")
    events = [{"event": "started", "nodeid": NODES[0]}]
    for node, value in zip(NODES, seconds, strict=True):
        events += [{"event": "report", "nodeid": node, "phase": phase, "seconds": value / 2} for phase in ("setup", "call")]
    (root / "group-001.progress.jsonl").write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
    return str(root)


def test_each_module_keeps_the_median_run_of_its_slowest_platform(tmp_path, capsys):
    output = tmp_path / "durations.json"
    runs = [run_directory(tmp_path / str(index) / "linux", values) for index, values in
            enumerate([(1, 2, 30), (2, 4, 10), (50, 60, 20)])]
    runs.append(run_directory(tmp_path / "mac", (4, 6, 12), system="Darwin"))
    assert main([*runs, "--output", str(output)]) == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document == {"schema_version": "suite-durations/v1", "unmeasured_test_seconds": 10.0,
                        "modules": {"tests/test_a.py": 10.0, "tests/test_b.py": 20.0}}
    assert "2 modules" in capsys.readouterr().out


def test_an_isolated_case_is_measured_apart_from_its_module(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.run_test_groups.ISOLATED_TESTS", frozenset({"tests/test_a.py::two"}))
    output = tmp_path / "durations.json"
    assert main([run_directory(tmp_path / "run", (1, 2, 30)), "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["modules"] == {
        "tests/test_a.py": 1.0, "tests/test_a.py::two": 2.0, "tests/test_b.py": 30.0}


@pytest.mark.parametrize("damage", ["failed", "interrupted", "no_manifest", "no_progress"])
def test_incomplete_evidence_leaves_the_committed_durations_unchanged(tmp_path, capsys, damage):
    output = tmp_path / "durations.json"
    output.write_text("original", encoding="utf-8")
    run = tmp_path / "run"
    run_directory(run, (1, 1, 1), status=damage if damage in {"failed", "interrupted"} else "passed")
    if damage == "no_manifest":
        (run / "manifest.json").unlink()
    elif damage == "no_progress":
        (run / "group-001.progress.jsonl").unlink()
    assert main([str(run), "--output", str(output)]) == 1
    assert output.read_text(encoding="utf-8") == "original"
    assert "not measured" in capsys.readouterr().err
