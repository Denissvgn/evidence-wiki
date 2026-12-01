#!/usr/bin/env python3
"""Summarize one set of suite shard manifests, or compare a candidate set against a baseline set.

Each set is a directory holding the ``manifest.json`` files written by
``tools/run_test_groups.py``. A cell is one (system, architecture, Python major.minor)
runtime; every cell must carry every shard of one shared plan. Every check is fixed: the
group time limit is the one each manifest records, and nothing here can relax a failure.

Exit status: 0 when every check passes, 1 when a check fails, 2 when the input is not a
complete, consistent set (or the removal list is malformed).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

PASSING_OUTCOMES = frozenset({"passed", "skipped", "xfailed"})
NOT_RUN_OUTCOMES = frozenset({"skipped", "xfailed"})
PROCESS_LIMIT_EXIT = 124
SLOWEST_GROUPS = 10
TEXT_LIST_LIMIT = 20
OUTCOME_ORDER = ("passed", "skipped", "xfailed", "failed", "unresolved", "unexecuted")


class InputError(ValueError):
    """The manifests or the removal list cannot be used as evidence."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise InputError(message)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _node_list(value: object, where: str) -> list[str]:
    _require(isinstance(value, list) and all(isinstance(node, str) and node for node in value),
             f"{where}: expected a list of node identifiers")
    return value


def _check_row(row: object, where: str, *, group: bool) -> dict:
    _require(isinstance(row, dict), f"{where}: expected an object")
    _require(isinstance(row.get("label"), str) and row["label"], f"{where}: missing label")
    _require(type(row.get("exit_code")) is int, f"{where}: missing exit code")
    if group:
        _require(_is_number(row.get("seconds")), f"{where}: missing seconds")
    result = row.get("result")
    _require(result is None or isinstance(result, dict), f"{where}: malformed result")
    if result is not None:
        for key in ("collected", "executed"):
            _node_list(result.get(key, []), f"{where}: {key}")
        _require(isinstance(result.get("case_outcomes", {}), dict), f"{where}: malformed case outcomes")
    return row


def _load_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InputError(f"{path}: unreadable manifest ({error})") from error
    where = str(path)
    _require(isinstance(manifest, dict), f"{where}: expected an object")
    runtime, shard = manifest.get("runtime"), manifest.get("shard")
    _require(isinstance(runtime, dict) and all(isinstance(runtime.get(key), str) and runtime[key]
                                               for key in ("system", "architecture", "python")),
             f"{where}: missing runtime identity")
    _require(isinstance(shard, dict) and type(shard.get("index")) is int and type(shard.get("count")) is int
             and 1 <= shard["index"] <= shard["count"], f"{where}: invalid shard")
    _require(type(manifest.get("group_size")) is int and manifest["group_size"] >= 1, f"{where}: invalid group size")
    _require(isinstance(manifest.get("commit"), str) and manifest["commit"], f"{where}: missing commit")
    _require(_is_number(manifest.get("timeout")) and manifest["timeout"] > 0, f"{where}: invalid timeout")
    _require(isinstance(manifest.get("status"), str), f"{where}: missing status")
    collection = _check_row(manifest.get("collection"), f"{where}: collection", group=False)
    _require(isinstance(collection.get("result"), dict) and "collected" in collection["result"],
             f"{where}: collection did not record a node list")
    nodes = _node_list(collection["result"]["collected"], f"{where}: collection")
    _require(len(nodes) == len(set(nodes)), f"{where}: collection repeats a node")
    for key in ("groups", "combined_orders"):
        _require(isinstance(manifest.get(key), list), f"{where}: missing {key}")
        for number, row in enumerate(manifest[key]):
            _check_row(row, f"{where}: {key}[{number}]", group=True)
    return manifest


def cell_name(manifest: dict) -> str:
    runtime = manifest["runtime"]
    version = ".".join(runtime["python"].split(".")[:2])
    return f"{runtime['system']}/{runtime['architecture']}/{version}"


def load_set(directory: Path) -> dict:
    """Read every manifest below ``directory`` and require one complete, consistent plan."""
    _require(directory.is_dir(), f"{directory}: not a directory")
    paths = sorted(directory.rglob("manifest.json"))
    _require(bool(paths), f"{directory}: no manifest.json found")
    cells: dict[str, dict[int, dict]] = {}
    for path in paths:
        manifest = _load_manifest(path)
        shards = cells.setdefault(cell_name(manifest), {})
        index = manifest["shard"]["index"]
        _require(index not in shards, f"{directory}: {cell_name(manifest)} has more than one shard {index}")
        shards[index] = manifest
    every = [manifest for shards in cells.values() for manifest in shards.values()]
    for key, label in (("commit", "commit"), ("group_size", "group size")):
        values = sorted({str(manifest[key]) for manifest in every})
        _require(len(values) == 1, f"{directory}: more than one {label} in the set ({', '.join(values)})")
    counts = sorted({manifest["shard"]["count"] for manifest in every})
    _require(len(counts) == 1, f"{directory}: more than one shard count in the set ({counts})")
    for name, shards in cells.items():
        missing = sorted(set(range(1, counts[0] + 1)) - set(shards))
        _require(not missing, f"{directory}: {name} is missing shard(s) {missing} of {counts[0]}")
        lists = {tuple(shard["collection"]["result"]["collected"]) for shard in shards.values()}
        _require(len(lists) == 1, f"{directory}: {name} shards collected different node lists")
    return {"directory": str(directory), "commit": every[0]["commit"], "shard_count": counts[0],
            "group_size": every[0]["group_size"], "manifests": len(every),
            "cells": {name: cells[name] for name in sorted(cells)}}


def _failure(scope: str, cell: str, check: str, subject: str, detail: str = "") -> dict:
    return {"set": scope, "cell": cell, "check": check, "subject": subject, "detail": detail}


def _row_states(row: dict) -> dict[str, tuple[str, str]]:
    """State of every node a row selected: an accepted outcome, failed, unresolved or unexecuted."""
    result = row.get("result") or {}
    executed = set(result.get("executed", []))
    outcomes = result.get("case_outcomes", {})
    states = {}
    for node in result.get("collected", []):
        if node not in executed:
            states[node] = ("unexecuted", "collected but not executed")
        elif node not in outcomes:
            states[node] = ("unresolved", "executed without a case outcome")
        elif outcomes[node] in PASSING_OUTCOMES:
            states[node] = (outcomes[node], "")
        else:
            states[node] = ("failed", f"outcome {outcomes[node]!r}")
    return states


def _row_failures(scope: str, cell: str, row: dict, timeout: float) -> list[dict]:
    label = row["label"]
    problems = []
    if row["exit_code"] == PROCESS_LIMIT_EXIT:
        problems.append(_failure(scope, cell, "group_timeout", label, "stopped at the process limit (exit 124)"))
    elif row["exit_code"] != 0:
        problems.append(_failure(scope, cell, "group_exit", label, f"exit code {row['exit_code']}"))
    result_exit = (row.get("result") or {}).get("exit_code", 0)
    if result_exit != 0 and row["exit_code"] == 0:
        problems.append(_failure(scope, cell, "group_exit", label, f"recorded pytest exit status {result_exit}"))
    if row["seconds"] >= timeout:
        problems.append(_failure(scope, cell, "group_timeout", label,
                                 f"{row['seconds']:.1f} s is not under the {timeout:g} s limit"))
    for key, check in (("selection_matches", "group_selection"), ("execution_complete", "group_execution")):
        if row.get(key) is not True:
            problems.append(_failure(scope, cell, check, label, f"{key} is not true"))
    if "timeout_cleanup" in row:
        problems.append(_failure(scope, cell, "timeout_cleanup", label, "process tree was stopped at the limit"))
    return problems


def _modules(nodes: list[str]) -> list[str]:
    return sorted({node.split("::", 1)[0] for node in nodes})


def analyze_cell(scope: str, cell: str, shards: dict[int, dict]) -> dict:
    """Check one cell of one set and collect its nodes, final node states and group timings."""
    first = shards[min(shards)]
    nodes = list(first["collection"]["result"]["collected"])
    failures: list[dict] = []
    final: dict[str, tuple[str, str]] = {}
    timings = []
    group_total = 0
    for index in sorted(shards):
        manifest = shards[index]
        timeout = manifest["timeout"]
        where = f"shard {index}"
        if manifest["status"] != "passed":
            failures.append(_failure(scope, cell, "manifest_status", where, f"status is {manifest['status']!r}"))
        collection = manifest["collection"]
        if collection["exit_code"] != 0 or collection["result"].get("exit_code", 0) != 0:
            failures.append(_failure(scope, cell, "collection_exit", where, "collection did not pass"))
        for row in manifest["groups"]:
            group_total += 1
            failures += _row_failures(scope, cell, row, timeout)
            collected = (row.get("result") or {}).get("collected", [])
            for node, state in _row_states(row).items():
                if node not in final:
                    final[node] = state
                else:
                    failures.append(_failure(scope, cell, "unplanned_node", node, f"in more than one group ({row['label']})"))
            timings.append({"shard": index, "label": row["label"], "seconds": row["seconds"], "timeout": timeout,
                            "margin": timeout - row["seconds"], "nodes": len(collected),
                            "modules": _modules(collected), "node_list": tuple(collected)})
        for row in manifest["combined_orders"]:
            failures += _row_failures(scope, cell, row, timeout)
            for node, (state, detail) in _row_states(row).items():
                if state in {"failed", "unresolved", "unexecuted"}:
                    failures.append(_failure(scope, cell, f"{state}_node", node, f"{detail} in {row['label']}"))
    known = set(nodes)
    for node in sorted(set(final) - known):
        failures.append(_failure(scope, cell, "unplanned_node", node, "run by a group but not in the collection"))
        del final[node]
    for node in nodes:
        state, detail = final.get(node, ("unexecuted", "not assigned to any group"))
        final[node] = (state, detail)
        if state in {"failed", "unresolved", "unexecuted"}:
            failures.append(_failure(scope, cell, f"{state}_node", node, detail))
    counts = Counter(state for state, _ in final.values())
    timings.sort(key=lambda row: (-row["seconds"], row["shard"], row["label"]))
    return {"nodes": nodes, "states": {node: final[node][0] for node in nodes}, "failures": failures,
            "timings": timings, "groups": group_total, "outcomes": {key: counts[key] for key in OUTCOME_ORDER if counts[key]}}


def _public_timing(row: dict, baseline: dict | None = None) -> dict:
    result = {key: row[key] for key in ("shard", "label", "seconds", "timeout", "margin", "nodes", "modules")}
    if baseline is not None:
        match = baseline.get(row["node_list"]) if row["node_list"] else None
        result["baseline_seconds"] = None if match is None else match["seconds"]
        result["baseline_label"] = None if match is None else match["label"]
    return result


def _cell_report(analysis: dict, baseline_timings: dict | None = None) -> dict:
    timings = analysis["timings"]
    return {"totals": {"groups": analysis["groups"], "nodes": len(analysis["nodes"]),
                       "outcomes": analysis["outcomes"],
                       "slowest_group": _public_timing(timings[0], baseline_timings) if timings else None},
            "slowest_groups": [_public_timing(row, baseline_timings) for row in timings[:SLOWEST_GROUPS]],
            "failures": analysis["failures"]}


def _group_failures_sorted(failures: list[dict]) -> list[dict]:
    return sorted(failures, key=lambda row: (row["set"], row["cell"], row["check"], row["subject"], row["detail"]))


def summarize(directory: Path) -> dict:
    loaded = load_set(directory)
    cells, failures = {}, []
    for name, shards in loaded["cells"].items():
        analysis = analyze_cell("set", name, shards)
        cells[name] = _cell_report(analysis)
        failures += analysis["failures"]
    return {"command": "summarize", "ok": not failures, "set": _set_header(loaded), "cells": cells,
            "failures": _group_failures_sorted(failures)}


def _set_header(loaded: dict) -> dict:
    return {key: loaded[key] for key in ("directory", "commit", "shard_count", "group_size", "manifests")}


def load_removals(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise InputError(f"{path}: unreadable removal list ({error})") from error
    _require(isinstance(data, dict) and set(data) == {"removed"} and isinstance(data["removed"], list),
             f"{path}: expected an object with one key, 'removed', holding a list")
    removals: dict[str, str] = {}
    for number, entry in enumerate(data["removed"]):
        _require(isinstance(entry, dict) and set(entry) == {"node", "reason"}, f"{path}: removed[{number}] needs 'node' and 'reason'")
        node, reason = entry["node"], entry["reason"]
        _require(isinstance(node, str) and node.strip(), f"{path}: removed[{number}] has an empty node")
        _require(isinstance(reason, str) and reason.strip(), f"{path}: removed[{number}] needs a non-empty reason")
        _require(node not in removals, f"{path}: removed[{number}] repeats node {node}")
        removals[node] = reason
    return removals


def compare(baseline_dir: Path, candidate_dir: Path, removals_path: Path | None = None) -> dict:
    removals = load_removals(removals_path) if removals_path is not None else {}
    baseline, candidate = load_set(baseline_dir), load_set(candidate_dir)
    cells, failures = {}, []
    baseline_analysis = {name: analyze_cell("baseline", name, shards) for name, shards in baseline["cells"].items()}
    candidate_analysis = {name: analyze_cell("candidate", name, shards) for name, shards in candidate["cells"].items()}
    baseline_nodes = {node for analysis in baseline_analysis.values() for node in analysis["nodes"]}
    candidate_nodes = {node for analysis in candidate_analysis.values() for node in analysis["nodes"]}
    for name in sorted(set(baseline_analysis) | set(candidate_analysis)):
        old, new = baseline_analysis.get(name), candidate_analysis.get(name)
        if old is not None:
            failures += old["failures"]
        if new is None:
            failures.append(_failure("candidate", name, "missing_cell", name, "cell is in the baseline but not the candidate"))
            cells[name] = {"in_baseline": True, "in_candidate": False, "added": [], "removed": [],
                           "newly_not_run": [], "failures": []}
            continue
        failures += new["failures"]
        by_nodes = {} if old is None else {row["node_list"]: row for row in old["timings"] if row["node_list"]}
        report = _cell_report(new, by_nodes)
        added = sorted(set(new["nodes"]) - set(old["nodes"])) if old else []
        removed = sorted(set(old["nodes"]) - set(new["nodes"])) if old else []
        not_run = sorted(node for node in set(old["nodes"]) & set(new["nodes"])
                         if old["states"][node] == "passed" and new["states"][node] in NOT_RUN_OUTCOMES) if old else []
        for node in removed:
            if node not in removals:
                failures.append(_failure("candidate", name, "unlisted_removal", node, "removed without a removal-list entry"))
        for node in not_run:
            failures.append(_failure("candidate", name, "newly_not_run", node,
                                     f"passed in the baseline, {new['states'][node]} in the candidate"))
        cells[name] = {"in_baseline": old is not None, "in_candidate": True, "added": added, "removed": removed,
                       "newly_not_run": not_run, **report}
    for node in sorted(removals):
        if node in candidate_nodes:
            failures.append(_failure("candidate", "-", "stale_removal", node, "still collected in the candidate"))
        if node not in baseline_nodes:
            failures.append(_failure("candidate", "-", "stale_removal", node, "was never collected in the baseline"))
    for name, cell in cells.items():
        cell["failures"] = _group_failures_sorted([row for row in failures if row["cell"] == name])
    failures = _group_failures_sorted(failures)
    return {"command": "compare", "ok": not failures, "baseline": _set_header(baseline),
            "candidate": _set_header(candidate), "removals": [{"node": node, "reason": removals[node]} for node in sorted(removals)],
            "cells": cells, "failures": failures}


def _limited(nodes: list[str]) -> list[str]:
    shown = [f"    {node}" for node in nodes[:TEXT_LIST_LIMIT]]
    if len(nodes) > TEXT_LIST_LIMIT:
        shown.append(f"    ... and {len(nodes) - TEXT_LIST_LIMIT} more")
    return shown


def _timing_line(row: dict) -> str:
    line = (f"  shard {row['shard']} {row['label']}: {row['seconds']:.1f} s, margin {row['margin']:.1f} s, "
            f"{row['nodes']} nodes [{', '.join(row['modules'])}]")
    if "baseline_seconds" in row:
        line += ("; baseline: no identical group" if row["baseline_seconds"] is None
                 else f"; baseline {row['baseline_label']} {row['baseline_seconds']:.1f} s")
    return line


def render_text(report: dict) -> str:
    lines = []
    if report["command"] == "summarize":
        header = report["set"]
        lines.append(f"Suite {header['commit']}: {header['manifests']} manifests, {header['shard_count']} shards, "
                     f"group size {header['group_size']}")
    else:
        for key in ("baseline", "candidate"):
            header = report[key]
            lines.append(f"{key.capitalize()} {header['commit']}: {header['manifests']} manifests, "
                         f"{header['shard_count']} shards, group size {header['group_size']}")
        for entry in report["removals"]:
            lines.append(f"Removal listed: {entry['node']} ({entry['reason']})")
    for name, cell in report["cells"].items():
        lines.append(f"Cell {name}")
        if not cell.get("in_candidate", True):
            lines.append("  missing from the candidate")
            continue
        if report["command"] == "compare":
            if not cell["in_baseline"]:
                lines.append("  not in the baseline")
            lines.append(f"  added {len(cell['added'])}, removed {len(cell['removed'])}, "
                         f"newly not run {len(cell['newly_not_run'])}")
            for key in ("added", "removed", "newly_not_run"):
                if cell[key]:
                    lines.append(f"  {key}:")
                    lines += _limited(cell[key])
        totals = cell["totals"]
        outcomes = ", ".join(f"{key} {value}" for key, value in totals["outcomes"].items()) or "none"
        lines.append(f"  groups {totals['groups']}, nodes {totals['nodes']}, outcomes: {outcomes}")
        slowest = totals["slowest_group"]
        if slowest:
            lines.append(f"  slowest group: shard {slowest['shard']} {slowest['label']} {slowest['seconds']:.1f} s "
                         f"of {slowest['timeout']:g} s")
        lines.append(f"  slowest {len(cell['slowest_groups'])} groups:")
        lines += [_timing_line(row) for row in cell["slowest_groups"]]
    if report["failures"]:
        lines.append(f"FAIL: {len(report['failures'])} problem(s)")
        for row in report["failures"]:
            detail = f": {row['detail']}" if row["detail"] else ""
            lines.append(f"  [{row['check']}] {row['set']} {row['cell']} {row['subject']}{detail}")
    else:
        lines.append("OK: every check passed")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("summarize", help="check and summarize one set of shard manifests")
    one.add_argument("set_dir", type=Path)
    two = commands.add_parser("compare", help="compare a candidate set with a baseline set")
    two.add_argument("baseline_dir", type=Path)
    two.add_argument("candidate_dir", type=Path)
    two.add_argument("--removals", type=Path, help="JSON file listing intentionally removed nodes with reasons")
    for sub in (one, two):
        sub.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        report = (summarize(args.set_dir) if args.command == "summarize"
                  else compare(args.baseline_dir, args.candidate_dir, args.removals))
    except InputError as error:
        print(f"Invalid input: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.format == "json" else render_text(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
