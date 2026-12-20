"""Suite manifest comparison fails on lost, failed, unrun or too-slow tests and rejects incomplete sets."""

import copy
import json

import pytest

from tools.compare_suite_manifests import main

LINUX = ("Linux", "X64", "3.14.7")
MACOS = ("Darwin", "ARM64", "3.14.7")
COMMIT = "a" * 40
A1, A2, B1, C1, C2 = ("tests/test_a.py::one", "tests/test_a.py::two", "tests/test_b.py::one",
                      "tests/test_c.py::one", "tests/test_c.py::two")
GROUPS = [[A1, A2], [B1], [C1, C2]]
LIMIT = 1800


def row(label, nodes, *, seconds=10.0, outcomes=None, exit_code=0):
    outcomes = {node: "passed" for node in nodes} if outcomes is None else outcomes
    return {"label": label, "command": [], "exit_code": exit_code, "seconds": seconds,
            "result": {"collected": list(nodes), "executed": list(nodes), "exit_code": exit_code,
                       "case_outcomes": dict(outcomes), "outcomes": {}},
            "selection_matches": True, "execution_complete": True}


def manifest(cell, index, count, groups, *, commit=COMMIT, group_size=2, combined=()):
    nodes = [node for group in groups for node in group]
    system, architecture, python = cell
    selected = [(number, members) for number, members in enumerate(groups, 1) if (number - 1) % count == index - 1]
    return {"runtime": {"system": system, "architecture": architecture, "python": python, "machine": "x"},
            "shard": {"index": index, "count": count}, "group_size": group_size, "commit": commit,
            "timeout": LIMIT, "status": "passed", "sources_unchanged": True,
            "collection": {"label": "collection", "exit_code": 0, "seconds": 1.0,
                           "result": {"collected": nodes, "executed": [], "exit_code": 0, "case_outcomes": {}}},
            "groups": [row(f"group-{number:03}", members) for number, members in selected],
            "combined_orders": [row(label, order) for label, order in combined] if index == 1 else []}


def make_set(root, name, *, cells=(LINUX,), groups=GROUPS, count=2, edit=None, **options):
    """Write one manifest per cell and shard; ``edit`` may change them first, keyed by (cell, index)."""
    manifests = {(cell, index): manifest(cell, index, count, groups, **options)
                 for cell in cells for index in range(1, count + 1)}
    if edit is not None:
        edit(manifests)
    for (cell, index), data in manifests.items():
        target = root / name / f"{'-'.join(cell)}-shard-{index}"
        target.mkdir(parents=True, exist_ok=True)
        (target / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return root / name


def group_row(manifests, number, cell=LINUX):
    """The row of group ``number`` (1-based) in the cell; two shards place groups round-robin."""
    shard = manifests[(cell, 2 if number % 2 == 0 else 1)]
    return next(item for item in shard["groups"] if item["label"] == f"group-{number:03}")


def run(capsys, *arguments):
    code = main([str(argument) for argument in arguments])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def checks(capsys, *arguments):
    code, out, _ = run(capsys, *arguments, "--format", "json")
    return code, json.loads(out)


def failed_checks(report):
    return {(row["check"], row["subject"]) for row in report["failures"]}


@pytest.fixture
def clean(tmp_path):
    return make_set(tmp_path, "baseline")


def candidate(tmp_path, groups=GROUPS, **options):
    return make_set(tmp_path, "candidate", groups=groups, **options)


def test_identical_sets_pass_and_summarize_reports_totals(tmp_path, clean, capsys):
    code, out, _ = run(capsys, "summarize", clean)
    assert code == 0 and "OK: every check passed" in out and "groups 3, combined orders 0, nodes 5, outcomes: passed 5" in out
    code, report = checks(capsys, "compare", clean, candidate(tmp_path))
    assert code == 0 and report["ok"] and report["failures"] == []


def test_added_nodes_are_reported_but_not_a_failure(tmp_path, clean, capsys):
    new = [*GROUPS, ["tests/test_d.py::one"]]
    code, report = checks(capsys, "compare", clean, candidate(tmp_path, new))
    assert code == 0 and report["cells"]["Linux/X64/3.14"]["added"] == ["tests/test_d.py::one"]


def test_removed_node_not_on_the_list_fails(tmp_path, clean, capsys):
    code, report = checks(capsys, "compare", clean, candidate(tmp_path, [[A1, A2], [B1], [C1]]))
    assert code == 1 and ("unlisted_removal", C2) in failed_checks(report)
    assert report["cells"]["Linux/X64/3.14"]["removed"] == [C2]


def removal_file(tmp_path, entries):
    path = tmp_path / "removals.json"
    path.write_text(json.dumps({"removed": entries}), encoding="utf-8")
    return path


def test_removed_node_on_the_list_passes(tmp_path, clean, capsys):
    path = removal_file(tmp_path, [{"node": C2, "reason": "merged into one"}])
    code, report = checks(capsys, "compare", clean, candidate(tmp_path, [[A1, A2], [B1], [C1]]), "--removals", path)
    assert code == 0 and report["removals"] == [{"node": C2, "reason": "merged into one"}]


def test_stale_removal_entries_fail(tmp_path, clean, capsys):
    path = removal_file(tmp_path, [{"node": C2, "reason": "x"}, {"node": "tests/test_z.py::none", "reason": "x"}])
    code, report = checks(capsys, "compare", clean, candidate(tmp_path), "--removals", path)
    assert code == 1
    assert {("stale_removal", C2), ("stale_removal", "tests/test_z.py::none")} <= failed_checks(report)


def test_removal_still_collected_in_another_cell_is_stale(tmp_path, capsys):
    base = make_set(tmp_path, "baseline", cells=(LINUX, MACOS))
    new = make_set(tmp_path, "candidate", cells=(LINUX, MACOS), edit=lambda manifests: [
        _drop_node(data, C2) for (cell, _), data in manifests.items() if cell == LINUX])
    path = removal_file(tmp_path, [{"node": C2, "reason": "x"}])
    code, report = checks(capsys, "compare", base, new, "--removals", path)
    assert code == 1 and ("stale_removal", C2) in failed_checks(report)
    assert ("unlisted_removal", C2) not in failed_checks(report)


def _drop_node(data, node):
    data["collection"]["result"]["collected"].remove(node)
    for item in data["groups"] + data["combined_orders"]:
        for key in ("collected", "executed"):
            if node in item["result"][key]:
                item["result"][key].remove(node)
        item["result"]["case_outcomes"].pop(node, None)


@pytest.mark.parametrize("entries", [
    [{"node": C2, "reason": ""}], [{"node": C2, "reason": "  "}], [{"node": C2}], [{"node": "", "reason": "x"}],
    [{"node": C2, "reason": "x", "extra": 1}], [{"node": C2, "reason": "x"}, {"node": C2, "reason": "y"}],
    "not a list"])
def test_malformed_removal_list_is_invalid_input(tmp_path, clean, capsys, entries):
    path = removal_file(tmp_path, entries)
    code, _, err = run(capsys, "compare", clean, candidate(tmp_path), "--removals", path)
    assert code == 2 and ("removal" in err or "removed" in err)


def test_unreadable_removal_list_is_invalid_input(tmp_path, clean, capsys):
    path = tmp_path / "removals.json"
    path.write_text("{", encoding="utf-8")
    assert run(capsys, "compare", clean, candidate(tmp_path), "--removals", path)[0] == 2


def edit_group(number, change, cell=LINUX):
    def edit(manifests):
        change(group_row(manifests, number, cell))
    return edit


def set_outcome(node, outcome):
    return lambda item: item["result"]["case_outcomes"].__setitem__(node, outcome)


def drop_outcome(node):
    return lambda item: item["result"]["case_outcomes"].pop(node)


def not_executed(node):
    return lambda item: item["result"]["executed"].remove(node)


def set_key(key, value):
    return lambda item: item.__setitem__(key, value)


GROUP_FAULTS = [
    ("failed_node", A1, edit_group(1, set_outcome(A1, "failed"))),
    ("failed_node", A1, edit_group(1, set_outcome(A1, "error"))),
    ("unresolved_node", A2, edit_group(1, drop_outcome(A2))),
    ("unexecuted_node", A2, edit_group(1, not_executed(A2))),
    ("group_exit", "group-001", edit_group(1, set_key("exit_code", 1))),
    ("group_exit", "group-001", edit_group(1, lambda item: item["result"].__setitem__("exit_code", 1))),
    ("group_timeout", "group-001", edit_group(1, set_key("exit_code", 124))),
    ("group_timeout", "group-001", edit_group(1, set_key("seconds", LIMIT))),
    ("group_timeout", "group-001", edit_group(1, set_key("seconds", LIMIT + 5))),
    ("group_selection", "group-001", edit_group(1, set_key("selection_matches", False))),
    ("group_execution", "group-001", edit_group(1, set_key("execution_complete", False))),
    ("timeout_cleanup", "group-001", edit_group(1, set_key("timeout_cleanup", {"survivors": []}))),
]


@pytest.mark.parametrize(("check", "subject", "edit"), GROUP_FAULTS)
def test_group_faults_fail_in_the_candidate_and_in_the_baseline(tmp_path, capsys, check, subject, edit):
    good = make_set(tmp_path, "good")
    code, report = checks(capsys, "compare", good, make_set(tmp_path, "bad", edit=edit))
    assert code == 1 and (check, subject) in failed_checks(report)
    assert {row["set"] for row in report["failures"] if row["check"] == check} == {"candidate"}
    code, report = checks(capsys, "compare", make_set(tmp_path, "bad2", edit=edit), good)
    assert code == 1 and (check, subject) in failed_checks(report)
    assert {row["set"] for row in report["failures"] if row["check"] == check} == {"baseline"}
    code, report = checks(capsys, "summarize", make_set(tmp_path, "bad3", edit=edit))
    assert code == 1 and (check, subject) in failed_checks(report)


def test_just_under_the_limit_passes(tmp_path, capsys):
    code, report = checks(capsys, "summarize",
                          make_set(tmp_path, "s", edit=edit_group(1, set_key("seconds", LIMIT - 0.5))))
    assert code == 0
    assert report["cells"]["Linux/X64/3.14"]["totals"]["slowest_group"]["margin"] == 0.5


def test_a_shorter_recorded_limit_is_honoured(tmp_path, capsys):
    def edit(manifests):
        for data in manifests.values():
            data["timeout"] = 5
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit))
    assert code == 1 and ("group_timeout", "group-001") in failed_checks(report)
    assert report["cells"]["Linux/X64/3.14"]["totals"]["group_limit"] == 5


def test_node_missing_from_every_group_is_unexecuted(tmp_path, capsys):
    def edit(manifests):
        for data in manifests.values():
            data["groups"] = [item for item in data["groups"] if item["label"] != "group-002"]
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit))
    assert code == 1 and ("unexecuted_node", B1) in failed_checks(report)
    assert report["failures"][0]["detail"] == "not assigned to any group"


def test_node_in_two_groups_or_outside_the_collection_is_unplanned(tmp_path, capsys):
    def edit(manifests):
        extra = row("group-004", [B1, "tests/test_z.py::extra"])
        manifests[(LINUX, 2)]["groups"].append(extra)
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit))
    assert code == 1
    assert {("unplanned_node", B1), ("unplanned_node", "tests/test_z.py::extra")} <= failed_checks(report)


def test_manifest_status_and_collection_exit_fail(tmp_path, capsys):
    def edit(manifests):
        manifests[(LINUX, 2)]["status"] = "failed"
        manifests[(LINUX, 1)]["collection"]["exit_code"] = 2
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit))
    assert code == 1 and {("manifest_status", "shard 2"), ("collection_exit", "shard 1")} <= failed_checks(report)


@pytest.mark.parametrize(("change", "check"), [
    (set_outcome(C1, "failed"), "failed_node"), (drop_outcome(C1), "unresolved_node"),
    (not_executed(C1), "unexecuted_node"), (set_key("exit_code", 1), "group_exit"),
    (set_key("seconds", LIMIT), "group_timeout"), (set_key("selection_matches", False), "group_selection"),
    (set_key("execution_complete", False), "group_execution")])
def test_combined_order_rows_are_checked_like_groups(tmp_path, capsys, change, check):
    def edit(manifests):
        change(manifests[(LINUX, 1)]["combined_orders"][0])
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", combined=[("combined-forward", [C1, C2])], edit=edit))
    assert code == 1 and check in {row["check"] for row in report["failures"]}
    assert any("combined-forward" in (row["subject"] + row["detail"]) for row in report["failures"])


def test_passed_node_that_is_now_skipped_or_xfailed_fails(tmp_path, clean, capsys):
    for outcome in ("skipped", "xfailed"):
        new = make_set(tmp_path, outcome, edit=edit_group(1, set_outcome(A1, outcome)))
        code, report = checks(capsys, "compare", clean, new)
        assert code == 1 and ("newly_not_run", A1) in failed_checks(report)
        assert report["cells"]["Linux/X64/3.14"]["newly_not_run"] == [A1]


def test_node_already_skipped_in_the_baseline_may_stay_skipped(tmp_path, capsys):
    both = edit_group(1, set_outcome(A1, "skipped"))
    code, report = checks(capsys, "compare", make_set(tmp_path, "b", edit=both), make_set(tmp_path, "c", edit=both))
    assert code == 0 and report["cells"]["Linux/X64/3.14"]["totals"]["outcomes"] == {"passed": 4, "skipped": 1}


def test_cell_missing_from_the_candidate_fails_and_new_cell_is_checked_alone(tmp_path, capsys):
    base = make_set(tmp_path, "base", cells=(LINUX, MACOS))
    code, report = checks(capsys, "compare", base, make_set(tmp_path, "one", cells=(LINUX,)))
    assert code == 1 and ("missing_cell", "Darwin/ARM64/3.14") in failed_checks(report)
    code, report = checks(capsys, "compare", make_set(tmp_path, "one2", cells=(LINUX,)), base)
    assert code == 0 and report["cells"]["Darwin/ARM64/3.14"]["in_baseline"] is False


def test_slowest_groups_report_margin_modules_and_the_identical_baseline_group(tmp_path, capsys):
    def slow(manifests):
        group_row(manifests, 1)["seconds"] = 100.0
        group_row(manifests, 2)["seconds"] = 300.0
        group_row(manifests, 3)["seconds"] = 200.0
    base = make_set(tmp_path, "base", edit=slow)
    # A new first group renumbers the old ones: matching by label would pair unrelated groups.
    new_groups = [["tests/test_new.py::one"], *GROUPS]

    def renumbered(manifests):
        for data in manifests.values():
            for item in data["groups"]:
                item["seconds"] = {"group-002": 111.0, "group-003": 333.0, "group-004": 222.0}.get(item["label"], 5.0)
    new = make_set(tmp_path, "new", groups=new_groups, edit=renumbered)
    code, report = checks(capsys, "compare", base, new)
    assert code == 0
    slowest = report["cells"]["Linux/X64/3.14"]["slowest_groups"]
    assert [item["label"] for item in slowest] == ["group-003", "group-004", "group-002", "group-001"]
    first = slowest[0]
    assert (first["seconds"], first["margin"], first["modules"]) == (333.0, LIMIT - 333.0, ["tests/test_b.py"])
    assert (first["baseline_label"], first["baseline_seconds"]) == ("group-002", 300.0)
    assert [(item["baseline_label"], item["baseline_seconds"]) for item in slowest[1:]] == [
        ("group-003", 200.0), ("group-001", 100.0), (None, None)]
    assert report["cells"]["Linux/X64/3.14"]["totals"]["slowest_group"]["label"] == "group-003"


def test_only_the_ten_slowest_groups_are_listed(tmp_path, capsys):
    groups = [[f"tests/test_m{number:02}.py::one"] for number in range(12)]
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", groups=groups, count=2))
    assert code == 0 and len(report["cells"]["Linux/X64/3.14"]["slowest_groups"]) == 10
    assert report["cells"]["Linux/X64/3.14"]["totals"]["groups"] == 12


def test_json_output_shape(tmp_path, clean, capsys):
    code, report = checks(capsys, "summarize", clean)
    assert code == 0 and list(report) == ["command", "ok", "set", "cells", "failures"]
    assert report["set"] == {"directory": str(clean), "commit": COMMIT, "shard_counts": {"Linux/X64/3.14": 2}, "group_size": 2, "manifests": 2}
    cell = report["cells"]["Linux/X64/3.14"]
    assert list(cell) == ["totals", "slowest_groups", "failures"]
    assert cell["totals"]["outcomes"] == {"passed": 5} and cell["totals"]["nodes"] == 5
    assert set(cell["slowest_groups"][0]) == {"shard", "label", "seconds", "timeout", "margin", "nodes", "modules"}
    code, report = checks(capsys, "compare", clean, candidate(tmp_path))
    assert list(report) == ["command", "ok", "baseline", "candidate", "removals", "cells", "failures"]
    assert {"added", "removed", "newly_not_run", "in_baseline", "in_candidate"} <= set(report["cells"]["Linux/X64/3.14"])


def test_text_output_is_deterministic_and_names_failures(tmp_path, capsys):
    bad = make_set(tmp_path, "bad", edit=edit_group(1, set_outcome(A1, "failed")))
    first = run(capsys, "summarize", bad)
    assert first == run(capsys, "summarize", bad)
    assert first[0] == 1 and f"[failed_node] set Linux/X64/3.14 {A1}" in first[1]


def invalid(tmp_path, capsys, message, **make):
    code, out, err = run(capsys, "summarize", make_set(tmp_path, "bad", **make))
    assert code == 2 and out == "" and message in err


def test_missing_shard_is_invalid_input(tmp_path, capsys):
    def edit(manifests):
        del manifests[(MACOS, 2)]
    invalid(tmp_path, capsys, "1 of 2 shards (missing [2])", cells=(LINUX, MACOS), edit=edit)


def test_duplicate_shard_is_invalid_input(tmp_path, capsys):
    def edit(manifests):
        extra = copy.deepcopy(manifests[(LINUX, 1)])
        extra["runtime"]["python"] = "3.14.8"
        manifests[(LINUX, 99)] = extra
    code, out, err = run(capsys, "summarize", make_set(tmp_path, "bad", edit=edit))
    assert code == 2 and "more than one shard 1" in err
    assert out == ""


def test_mixed_commits_are_invalid_input(tmp_path, capsys):
    def edit(manifests):
        manifests[(LINUX, 2)]["commit"] = "b" * 40
    invalid(tmp_path, capsys, "more than one commit", edit=edit)


def test_mixed_shard_counts_group_sizes_and_collections_are_invalid_input(tmp_path, capsys):
    def counts(manifests):
        manifests[(LINUX, 2)]["shard"]["count"] = 3
    invalid(tmp_path, capsys, "more than one shard count", edit=counts)

    def sizes(manifests):
        manifests[(LINUX, 2)]["group_size"] = 3
    invalid(tmp_path, capsys, "more than one group size", edit=sizes)

    def lists(manifests):
        manifests[(LINUX, 2)]["collection"]["result"]["collected"].reverse()
    invalid(tmp_path, capsys, "different node lists", edit=lists)


def test_cells_may_use_different_shard_counts_but_each_stays_complete(tmp_path, capsys):
    def two_for_macos(manifests):
        for index in (1, 2):
            manifests[(MACOS, index)] = manifest(MACOS, index, 2, GROUPS)
        del manifests[(MACOS, 3)]

    baseline = make_set(tmp_path, "old", cells=(LINUX, MACOS), count=2)
    mixed = make_set(tmp_path, "new", cells=(LINUX, MACOS), count=3, edit=two_for_macos)
    code, report = checks(capsys, "compare", baseline, mixed)
    assert code == 0 and report["candidate"]["shard_counts"] == {"Darwin/ARM64/3.14": 2, "Linux/X64/3.14": 3}
    code, out, _ = run(capsys, "summarize", mixed)
    assert code == 0 and "5 manifests, shards: 2 Darwin/ARM64/3.14, 3 Linux/X64/3.14; group size 2" in out

    def incomplete(manifests):
        two_for_macos(manifests)
        del manifests[(LINUX, 3)]
    broken = make_set(tmp_path, "broken", cells=(LINUX, MACOS), count=3, edit=incomplete)
    code, _, error = run(capsys, "summarize", broken)
    assert code == 2 and "Linux/X64/3.14 has 2 of 3 shards (missing [3])" in error


def test_the_two_sets_may_have_different_commits(tmp_path, clean, capsys):
    code, report = checks(capsys, "compare", clean, candidate(tmp_path, commit="c" * 40))
    assert code == 0 and report["candidate"]["commit"] == "c" * 40


@pytest.mark.parametrize("damage", [
    lambda data: data.pop("runtime"), lambda data: data.pop("commit"), lambda data: data.pop("timeout"),
    lambda data: data["shard"].update(index=0), lambda data: data["groups"][0].pop("seconds"),
    lambda data: data["collection"].pop("result"), lambda data: data["groups"][0].update(exit_code="0")])
def test_malformed_manifest_is_invalid_input(tmp_path, capsys, damage):
    def edit(manifests):
        damage(manifests[(LINUX, 1)])
    assert run(capsys, "summarize", make_set(tmp_path, "bad", edit=edit))[0] == 2


def test_empty_unreadable_and_missing_directories_are_invalid_input(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    assert run(capsys, "summarize", tmp_path / "empty")[0] == 2
    assert run(capsys, "summarize", tmp_path / "absent")[0] == 2
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "manifest.json").write_text("{", encoding="utf-8")
    assert run(capsys, "summarize", tmp_path / "broken")[0] == 2


def test_invalid_input_in_either_set_is_exit_2(tmp_path, clean, capsys):
    assert run(capsys, "compare", clean, tmp_path / "absent")[0] == 2
    assert run(capsys, "compare", tmp_path / "absent", clean)[0] == 2


def with_timeout(value, seconds=None):
    def edit(manifests):
        for data in manifests.values():
            data["timeout"] = value
        if seconds is not None:
            group_row(manifests, 1)["seconds"] = seconds
    return edit


@pytest.mark.parametrize("value", [99999, 1800.5])
def test_a_longer_recorded_timeout_cannot_excuse_a_slow_group(tmp_path, capsys, value):
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=with_timeout(value, 2000.0)))
    assert code == 1 and ("group_timeout", "group-001") in failed_checks(report)
    assert report["cells"]["Linux/X64/3.14"]["totals"]["group_limit"] == LIMIT


def test_candidate_that_raises_the_recorded_timeout_fails_even_when_groups_are_fast(tmp_path, clean, capsys):
    code, report = checks(capsys, "compare", clean, candidate(tmp_path, edit=with_timeout(LIMIT + 1)))
    assert code == 1 and ("limit_raised", "timeout") in failed_checks(report)


def test_candidate_groups_are_judged_against_the_baseline_limit(tmp_path, capsys):
    base = make_set(tmp_path, "base", edit=with_timeout(100))
    new = make_set(tmp_path, "new", edit=with_timeout(100, 150.0))
    code, report = checks(capsys, "compare", base, new)
    assert code == 1 and ("group_timeout", "group-001") in failed_checks(report)
    lower = make_set(tmp_path, "lower", edit=with_timeout(50, 70.0))
    code, report = checks(capsys, "compare", base, lower)
    assert code == 1 and ("group_timeout", "group-001") in failed_checks(report)
    assert report["cells"]["Linux/X64/3.14"]["totals"]["group_limit"] == 50
    assert ("limit_raised", "timeout") not in failed_checks(report)


@pytest.mark.parametrize("value", [0, -1, "1800", None, True, 1e999])
def test_unusable_timeout_is_invalid_input(tmp_path, capsys, value):
    assert run(capsys, "summarize", make_set(tmp_path, "s", edit=with_timeout(value)))[0] == 2


def test_infinite_timeout_text_is_invalid_input(tmp_path, capsys):
    root = make_set(tmp_path, "s")
    path = next(root.rglob("manifest.json"))
    path.write_text(path.read_text(encoding="utf-8").replace('"timeout": 1800', '"timeout": Infinity'), encoding="utf-8")
    code, _, err = run(capsys, "summarize", root)
    assert code == 2 and "Infinity" in err


def test_shards_of_one_cell_with_different_timeouts_are_invalid_input(tmp_path, capsys):
    def edit(manifests):
        manifests[(LINUX, 2)]["timeout"] = 900
    invalid(tmp_path, capsys, "different timeouts", edit=edit)


def test_deleted_combined_order_rows_fail(tmp_path, capsys):
    orders = [("combined-forward", [C1, C2]), ("combined-reverse", [C2, C1])]
    base = make_set(tmp_path, "base", combined=orders)
    code, report = checks(capsys, "compare", base, make_set(tmp_path, "same", combined=orders))
    assert code == 0 and report["cells"]["Linux/X64/3.14"]["totals"]["combined_orders"] == 2
    code, report = checks(capsys, "compare", base, make_set(tmp_path, "one", combined=orders[:1]))
    assert code == 1 and failed_checks(report) == {("missing_combined_order", "combined-reverse")}
    code, report = checks(capsys, "compare", base, make_set(tmp_path, "none"))
    assert code == 1 and len(report["failures"]) == 2
    code, _ = checks(capsys, "compare", make_set(tmp_path, "none2"), make_set(tmp_path, "extra", combined=orders))
    assert code == 0


@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), -1.0, "5", None])
def test_unusable_seconds_are_invalid_input(tmp_path, capsys, seconds):
    root = make_set(tmp_path, "s", edit=edit_group(1, set_key("seconds", 1.0)))
    path = next(root.rglob("manifest.json"))
    text = json.dumps(json.loads(path.read_text(encoding="utf-8")), allow_nan=True)
    data = json.loads(text)
    data["groups"][0]["seconds"] = seconds
    path.write_text(json.dumps(data, allow_nan=True), encoding="utf-8")
    assert run(capsys, "summarize", root)[0] == 2


def test_json_output_never_contains_non_finite_numbers(tmp_path, clean, capsys):
    _, out, _ = run(capsys, "summarize", clean, "--format", "json")
    json.loads(out, parse_constant=lambda name: pytest.fail(name))


def test_duplicate_object_keys_are_invalid_input(tmp_path, clean, capsys):
    path = next(clean.rglob("manifest.json"))
    path.write_text(path.read_text(encoding="utf-8").replace('"status": "passed"', '"status": "failed", "status": "passed"'),
                    encoding="utf-8")
    code, _, err = run(capsys, "summarize", clean)
    assert code == 2 and "duplicate object key" in err
    removals = tmp_path / "removals.json"
    removals.write_text('{"removed": [], "removed": []}', encoding="utf-8")
    assert run(capsys, "compare", clean, clean, "--removals", removals)[0] == 2


@pytest.mark.parametrize("damage", [
    lambda data: data["groups"][0]["result"]["case_outcomes"].__setitem__(A1, ["passed"]),
    lambda data: data["groups"][0]["result"]["case_outcomes"].__setitem__(A1, 5),
    lambda data: data["shard"].update(count=10**400),
    lambda data: data["shard"].update(index=10**400),
    lambda data: data.update(group_size=10**400),
    lambda data: data["groups"][0].update(seconds=10**400),
    lambda data: data.update(runtime=[]), lambda data: data.update(groups={}), lambda data: data.update(collection=[]),
    lambda data: data["groups"][0]["result"].update(collected=[[]]),
    lambda data: data["groups"][0]["result"].pop("exit_code"),
    lambda data: data["collection"]["result"].update(collected=[])])
def test_hostile_shapes_are_invalid_input_not_tracebacks(tmp_path, capsys, damage):
    def edit(manifests):
        damage(manifests[(LINUX, 1)])
    assert run(capsys, "summarize", make_set(tmp_path, "bad", edit=edit))[0] == 2


def test_absurd_shard_count_is_rejected_without_building_a_range(tmp_path, capsys):
    def edit(manifests):
        for data in manifests.values():
            data["shard"]["count"] = 10**15
    code, _, err = run(capsys, "summarize", make_set(tmp_path, "bad", edit=edit))
    assert code == 2 and "of 1000000000000000 shards" in err


def test_deeply_nested_json_is_invalid_input(tmp_path, clean, capsys):
    next(clean.rglob("manifest.json")).write_text("[" * 100000, encoding="utf-8")
    assert run(capsys, "summarize", clean)[0] == 2


@pytest.mark.parametrize("key", ["collected", "executed"])
def test_a_row_listing_a_node_twice_fails(tmp_path, capsys, key):
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit_group(
        1, lambda item: item["result"][key].append(A1))))
    assert code == 1 and ("duplicate_node", A1) in failed_checks(report)


def test_duplicate_node_in_a_combined_row_fails(tmp_path, capsys):
    def edit(manifests):
        manifests[(LINUX, 1)]["combined_orders"][0]["result"]["executed"].append(C1)
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", combined=[("combined-forward", [C1, C2])], edit=edit))
    assert code == 1 and ("duplicate_node", C1) in failed_checks(report)


@pytest.mark.parametrize("value", [False, None, "true", 1])
def test_passed_manifest_must_say_sources_were_unchanged(tmp_path, capsys, value):
    def edit(manifests):
        manifests[(LINUX, 2)]["sources_unchanged"] = value
    code, report = checks(capsys, "summarize", make_set(tmp_path, "s", edit=edit))
    assert code == 1 and ("sources_changed", "shard 2") in failed_checks(report)


def test_symlinked_manifest_is_invalid_input(tmp_path, clean, capsys):
    real = next(clean.rglob("manifest.json"))
    target = tmp_path / "elsewhere.json"
    target.write_text(real.read_text(encoding="utf-8"), encoding="utf-8")
    real.unlink()
    real.symlink_to(target)
    code, _, err = run(capsys, "summarize", clean)
    assert code == 2 and "symlink" in err


def test_symlinked_directories_are_not_followed_and_the_message_says_so(tmp_path, capsys):
    source = make_set(tmp_path, "source")
    holder = tmp_path / "holder"
    holder.mkdir()
    (holder / "linked").symlink_to(source, target_is_directory=True)
    code, _, err = run(capsys, "summarize", holder)
    assert code == 2 and "symlink(s) skipped, not followed" in err and "linked" in err


def test_removal_is_judged_per_cell_and_a_partial_removal_always_fails(tmp_path, capsys):
    base = make_set(tmp_path, "base", cells=(LINUX, MACOS))
    new = make_set(tmp_path, "new", cells=(LINUX, MACOS), edit=lambda manifests: [
        _drop_node(data, C2) for (cell, _), data in manifests.items() if cell == MACOS])
    code, report = checks(capsys, "compare", base, new)
    assert code == 1
    assert [(row["cell"], row["check"]) for row in report["failures"]] == [("Darwin/ARM64/3.14", "unlisted_removal")]
    listed = removal_file(tmp_path, [{"node": C2, "reason": "gone on macOS"}])
    code, report = checks(capsys, "compare", base, new, "--removals", listed)
    assert code == 1 and ("stale_removal", C2) in failed_checks(report)


def test_failures_in_a_candidate_only_cell_are_reported(tmp_path, capsys):
    base = make_set(tmp_path, "base", cells=(LINUX,))
    new = make_set(tmp_path, "new", cells=(LINUX, MACOS), edit=lambda manifests: set_outcome(A1, "failed")(
        group_row(manifests, 1, MACOS)))
    code, report = checks(capsys, "compare", base, new)
    assert code == 1
    assert [(row["cell"], row["check"]) for row in report["failures"]] == [("Darwin/ARM64/3.14", "failed_node")]


def test_removal_file_with_extra_top_level_keys_is_invalid_input(tmp_path, clean, capsys):
    path = tmp_path / "removals.json"
    path.write_text(json.dumps({"removed": [], "note": "x"}), encoding="utf-8")
    assert run(capsys, "compare", clean, clean, "--removals", path)[0] == 2


def test_collection_that_repeats_a_node_is_invalid_input(tmp_path, capsys):
    def edit(manifests):
        for data in manifests.values():
            data["collection"]["result"]["collected"].append(A1)
    invalid(tmp_path, capsys, "repeats a node", edit=edit)


def test_candidate_with_a_longer_timeout_is_also_held_to_the_baseline_limit(tmp_path, capsys):
    base = make_set(tmp_path, "base", edit=with_timeout(100))
    new = make_set(tmp_path, "new", edit=with_timeout(LIMIT, 150.0))
    code, report = checks(capsys, "compare", base, new)
    assert code == 1 and {("limit_raised", "timeout"), ("group_timeout", "group-001")} <= failed_checks(report)


def test_empty_collection_in_every_shard_is_invalid_input(tmp_path, capsys):
    def edit(manifests):
        for data in manifests.values():
            data["collection"]["result"]["collected"] = []
    invalid(tmp_path, capsys, "collection is empty", edit=edit)


def test_output_is_never_invalid_json(tmp_path, clean, capsys, monkeypatch):
    import tools.compare_suite_manifests as tool
    monkeypatch.setattr(tool, "summarize", lambda directory: {"command": "summarize", "ok": True, "bad": float("nan")})
    with pytest.raises(ValueError, match="Out of range"):
        main(["summarize", str(clean), "--format", "json"])
    assert capsys.readouterr().out == ""


def test_unexpected_manifest_shapes_are_invalid_input(tmp_path, clean, capsys, monkeypatch):
    import tools.compare_suite_manifests as tool

    def explode(manifest, where):
        raise TypeError("unhashable")
    monkeypatch.setattr(tool, "_validate_manifest", explode)
    code, _, err = run(capsys, "summarize", clean)
    assert code == 2 and "malformed manifest" in err
