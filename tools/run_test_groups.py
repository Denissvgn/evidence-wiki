#!/usr/bin/env python3
"""Run the complete collection in bounded fresh processes and selected combined orders.

One shard normally runs its groups one after another. ``--workers`` runs that many group
processes side by side; every group keeps its own process, limit, log and record.

Every worker owns one temporary tree for the whole run, holding pytest's base and the temporary
directory of each group it runs. Code under test may refuse a path whose ancestors change while
it opens them, so no group creates or removes entries along another group's paths.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from queue import SimpleQueue

ROOT = Path(__file__).resolve().parents[1]
COMBINED_MODULES = (
    "tests/test_script_loader.py", "tests/test_script_host.py", "tests/test_library_workspace.py",
    "tests/test_provider_contract.py", "tests/test_provider_plugins.py",
)
# Each of these runs complete native research drives or builds a native session for every case,
# so its runtime alone approaches a group's process limit. Each forms a group of its own.
ISOLATED_MODULES = frozenset({
    "tests/test_coverage_session_drive.py",
    "tests/test_current_host_observation_changes.py",
    "tests/test_refresh_changed_source_cycles.py",
    "tests/test_repair_continuations_exhaustion_reference.py",
    "tests/test_repair_continuations_reference.py",
    "tests/test_repair_peer_reference.py",
    "tests/test_review_packet_execution.py",
    "tests/test_semantic_judging.py",
    "tests/test_semantic_judging_unknown_advisory.py",
    "tests/test_unaccepted_source_review.py",
})
# Every case of these functions runs such a drive of its own, but their modules hold more than one,
# which together would come close to the process limit. Each case forms a group of its own; the
# other tests of the module stay together. A test that shares a module's costly fixture does not
# belong here: the fixture would be built twice.
ISOLATED_TESTS = frozenset({
    "tests/test_agent_host_context.py::test_installed_closed_stdin_full_scripted_journey",
    "tests/test_artifact_delivery_execution.py::test_current_native_brief_is_published_once_before_terminal",
    "tests/test_calculation_session_drive.py::test_automatic_calculation_generated_refs_and_native_independent_acceptance",
    "tests/test_coverage_session_reference.py::test_authenticated_simulated_critic_blocks_terminal_without_native_review",
    "tests/test_coverage_session_reference.py::test_completed_counter_replay_withholds_stale_content_without_new_work",
    "tests/test_execution_session.py::test_public_failed_semantic_review_repairs_and_reevaluates",
    "tests/test_misquoted_claim_review.py::test_a_draft_that_cuts_its_quote_is_refused_before_any_review",
    "tests/test_misquoted_claim_review.py::test_a_misquoted_question_costs_nothing_more_and_keeps_the_other_answer",
    "tests/test_misquoted_claim_review.py::test_a_worker_is_told_which_quote_failed_and_repairs_it_before_the_review",
    "tests/test_misquoted_claim_review.py::test_an_old_cut_claim_does_not_refuse_the_draft_of_another_question",
    "tests/test_misquoted_claim_review.py::test_where_disagreement_is_resolved_the_repair_is_told_the_quote_and_no_review_is_paid",
    "tests/test_readability_execution.py::test_native_qualified_readability_keeps_scope_and_obtains_current_brief",
    "tests/test_readability_execution_material.py::test_hostile_readability_prose_cannot_be_applied_or_sign_a_review",
    "tests/test_readability_execution_material.py::test_native_qualified_readability_keeps_scope_and_obtains_current_brief",
    "tests/test_refused_draft.py::"
    "test_a_refused_draft_is_repaired_after_a_crash_between_its_two_records_and_a_failed_redraft",
    "tests/test_refused_draft.py::"
    "test_a_refused_first_draft_is_drafted_again_where_disagreement_is_resolved_and_work_planned",
    "tests/test_refused_draft.py::test_a_refused_targeted_repair_is_repeated_up_to_the_two_repairs_of_its_claim",
    "tests/test_refused_draft.py::test_no_redraft_is_paid_for_once_a_source_is_withdrawn",
    "tests/test_repair_continuations_refusal_reference.py::"
    "test_native_refuses_authenticated_wrong_source_or_computational_unit_repair",
    "tests/test_retraction_session.py::test_a_claim_on_a_retracted_source_costs_no_review_and_is_repaired_from_another",
    "tests/test_retraction_session.py::test_a_look_up_leaves_an_open_session_open_and_its_retraction_is_seen_next",
    "tests/test_review_services.py::test_actual_accepted_release_loses_only_expired_alternate_target_qualification",
    "tests/test_review_services.py::test_automatic_host_service_generation_review_and_exact_terminal_replay",
    "tests/test_review_services.py::test_predispatch_missing_runtime_service_uses_approved_actual_alternate",
    "tests/test_search_proposals_session.py::test_a_proposal_and_a_decision_leave_an_open_session_open_through_its_draft",
    "tests/test_semantic_judging.py::test_public_finite_wrong_value_cannot_release_synthetic_model_passes",
    "tests/test_unattended_example.py::test_wheel_only_headless_repair_export_refresh_and_separate_fixture_authority",
    "tests/test_worker_passages.py::"
    "test_a_session_answers_from_late_in_a_long_source_and_repairs_what_its_review_objects_to",
    "tests/test_worker_passages.py::test_a_targeted_repair_shows_the_place_of_the_objection",
})
# Each of these needs much of a wall-clock bound, its own or the process limit, and cannot be
# divided. A busy neighbour could then fail it without a defect, so its group runs alone.
SOLO_MODULES = frozenset({
    "tests/test_native_review_dependencies.py",
    "tests/test_refresh_changed_source_cycles.py",
    "tests/test_review_dependency_workload.py",
})
# The same for the isolated tests; every one of these is listed above as well.
SOLO_TESTS = frozenset({
    "tests/test_agent_host_context.py::test_installed_closed_stdin_full_scripted_journey",
})
# A solo group idles the other workers, so it weighs as if a second group ran beside it.
SOLO_WEIGHT = 2
# Measured seconds per module and per isolated case. They choose a shard and an order, never a selection or a limit.
# tools/measure_suite_durations.py refreshes them when the shards drift apart.
DURATIONS = Path("tools/suite_durations.json")
ASSIGNMENTS = ("round-robin", "balanced")
TIMEOUT_GRACE = 30.0
KILL_CONFIRMATION = 5.0
CANCEL_POLL = 0.5


def source_identity(root: Path) -> dict:
    roots = ("src/evidence_wiki", "workspace-template", "domain-packs", "tests", "tools", ".github")
    ignored = {"__pycache__", ".pytest_cache", ".ruff_cache"}
    files = {path for name in roots for path in (root / name).rglob("*")
             if path.is_file() and not ignored.intersection(path.relative_to(root).parts)
             and path.suffix not in {".pyc", ".pyo"}}
    files.update(root / name for name in ("pyproject.toml", "README.md", "CHANGELOG.md") if (root / name).is_file())
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(files)}


def function_of(node: str) -> str:
    return node.split("[", 1)[0]


def unit_of(node: str) -> str:
    """What a test is grouped and measured with: its own case if isolated, else its module."""
    return node if function_of(node) in ISOLATED_TESTS else node.split("::", 1)[0]


def groups(nodes: list[str], limit: int) -> list[list[str]]:
    """Keep each module intact apart from its isolated cases; release process state between groups.

    Groups follow the first test of each module or isolated case in collection order. An
    isolated one ends the group before it and forms its own, whatever its node count.
    """
    units: dict[str, list[str]] = {}
    for node in nodes:
        units.setdefault(unit_of(node), []).append(node)
    result, current = [], []
    for name, members in units.items():
        if name in ISOLATED_MODULES or "::" in name:
            if current:
                result.append(current)
                current = []
            result.append(list(members))
            continue
        if current and len(current) + len(members) > limit:
            result.append(current)
            current = []
        current.extend(members)
    if current:
        result.append(current)
    return result


def is_solo(members: list[str]) -> bool:
    return any(node.split("::", 1)[0] in SOLO_MODULES or function_of(node) in SOLO_TESTS for node in members)


def group_seconds(root: Path, planned: list[list[str]]) -> list[float]:
    """Estimate each group from its measured modules and isolated cases; a new one counts by its tests."""
    measured = json.loads((root / DURATIONS).read_text(encoding="utf-8"))
    modules, per_test = measured["modules"], measured["unmeasured_test_seconds"]
    if not all(type(value) in (int, float) and 0 <= value < float("inf") for value in (*modules.values(), per_test)):
        raise ValueError("suite durations must be finite and not negative")
    result = []
    for members in planned:
        names = {unit_of(node) for node in members}
        unmeasured = sum(unit_of(node) not in modules for node in members)
        result.append(float(sum(modules.get(name, 0) for name in sorted(names)) + unmeasured * per_test))
    return result


def assign(root: Path, planned: list[list[str]], shard_count: int, assignment: str) -> list[list[int]]:
    """Give every one-based group number to exactly one shard.

    The balanced plan places the heaviest group first, each on the shard with the least
    work so far. It is a function of committed files and the collection alone, so every
    shard and the verifier derive the same plan.
    """
    if assignment not in ASSIGNMENTS:
        raise ValueError("unknown shard assignment")
    numbers = range(1, len(planned) + 1)
    if assignment == "round-robin":
        return [[number for number in numbers if (number - 1) % shard_count == shard] for shard in range(shard_count)]
    weights = [seconds * (SOLO_WEIGHT if is_solo(members) else 1)
               for seconds, members in zip(group_seconds(root, planned), planned, strict=True)]
    shards: list[list[int]] = [[] for _ in range(shard_count)]
    loads = [0.0] * shard_count
    for number in sorted(numbers, key=lambda number: (-weights[number - 1], number)):
        # The group count breaks ties, so no shard stays empty while groups remain.
        shard = min(range(shard_count), key=lambda index: (loads[index], len(shards[index]), index))
        shards[shard].append(number)
        loads[shard] += weights[number - 1]
    return [sorted(shard) for shard in shards]


def process_table() -> dict[int, dict] | None:
    """Read live processes; a start time tells a recycled PID apart. None means unknown."""
    if os.name != "posix":
        return None
    table = {}
    try:
        if Path("/proc/self/stat").is_file():
            for entry in Path("/proc").iterdir():
                if not entry.name.isdigit():
                    continue
                try:
                    stat = (entry / "stat").read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                command, fields = stat.split("(", 1)[1].rsplit(")", 1)
                state, ppid, pgid, *rest = fields.split()
                table[int(entry.name)] = {"state": state, "ppid": int(ppid), "pgid": int(pgid),
                                          "start": rest[16], "command": command}
            return table
        listing = subprocess.run(["/bin/ps", "-axww", "-o", "pid=,ppid=,pgid=,state=,lstart=,ucomm="],  # noqa: S603 - fixed read-only process inventory.
                                 env={"LC_ALL": "C"}, capture_output=True, encoding="utf-8", errors="replace",
                                 timeout=10, check=False)
        if listing.returncode:
            return None
        for line in listing.stdout.splitlines():
            pid, ppid, pgid, state, *started = line.split(None, 9)
            table[int(pid)] = {"state": state, "ppid": int(ppid), "pgid": int(pgid),
                               "start": " ".join(started[:5]), "command": " ".join(started[5:])}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None
    return table


def live_tree(table: dict[int, dict], tracked: dict[int, dict]) -> dict[int, dict]:
    """Extend tracked processes through parent and process-group links; return those running."""
    def current(pid):
        return pid in tracked and pid in table and table[pid]["start"] == tracked[pid]["start"]

    grew = True
    while grew:
        grew = False
        for pid, row in table.items():
            # A process-group ID stays reserved while a member lives, even after its leader exits.
            in_group = row["pgid"] in tracked and (row["pgid"] not in table or current(row["pgid"]))
            if not current(pid) and (current(row["ppid"]) or in_group):
                tracked[pid] = row
                grew = True
    return {pid: row for pid, row in table.items() if current(pid) and not row["state"].startswith("Z")}


def stop_process_tree(process: subprocess.Popen, grace: float) -> dict:
    """Let pytest unwind, then kill everything still linked to it and record what remains.

    Detached children have their own sessions, so neither pytest's exit nor its process group
    reaches them, and an orphan loses the parent link that names it. The table is therefore read
    from the limit onward, before any link is lost. A process orphaned earlier cannot be named.
    """
    started = time.perf_counter()
    tracked: dict[int, dict] = {}

    def observe():
        table = process_table()
        if table is None:
            return None
        if process.returncode is None and process.pid in table:
            tracked.setdefault(process.pid, table[process.pid])
        return live_tree(table, tracked)

    forced: dict[int, dict] = {}
    try:
        observe()
        process.terminate()
        deadline = time.monotonic() + grace
        while process.poll() is None and time.monotonic() < deadline:
            observe()
            time.sleep(0.2)
        exited = process.poll() is not None
        # Freeze until the set stops growing so that nothing can fork away from the kill.
        deadline = time.monotonic() + KILL_CONFIRMATION
        while time.monotonic() < deadline:
            fresh = {pid: row for pid, row in (observe() or {}).items() if pid not in forced}
            if not fresh:
                break
            for pid in fresh:
                _send(pid, signal.SIGSTOP)
            forced.update(fresh)
        for pid in forced:
            _send(pid, signal.SIGKILL)
    finally:
        if process.poll() is None:
            process.kill()
    try:
        process.wait(timeout=KILL_CONFIRMATION)
    except subprocess.TimeoutExpired:
        pass
    deadline = time.monotonic() + KILL_CONFIRMATION
    survivors = observe()
    while survivors and time.monotonic() < deadline:
        time.sleep(0.05)
        survivors = observe()
    return {"grace_seconds": grace, "seconds": time.perf_counter() - started, "exited_in_grace": exited,
            "forced": _described(forced), "survivors": None if survivors is None else _described(survivors)}


def _wait(process: subprocess.Popen, timeout: float, cancelled: threading.Event) -> int:
    """Wait within the same limit, and stop early when the run is interrupted.

    An interrupt reaches the main thread only, so the threads that own the other
    processes learn of it here and stop their own trees.
    """
    deadline = time.monotonic() + timeout
    while True:
        if cancelled.is_set():
            raise KeyboardInterrupt
        remaining = deadline - time.monotonic()
        try:
            return process.wait(timeout=max(0.0, min(CANCEL_POLL, remaining)))
        except subprocess.TimeoutExpired:
            if remaining <= CANCEL_POLL:
                raise


def _send(pid: int, number: int) -> None:
    try:
        os.kill(pid, number)
    except (ProcessLookupError, PermissionError):
        pass


def _described(rows: dict[int, dict]) -> list[dict]:
    return [{"pid": pid, "command": row["command"]} for pid, row in sorted(rows.items())]


def temp_slots(count: int) -> list[Path]:
    """Make every worker's temporary tree before any group starts.

    Nothing adds to or removes from the shared parent afterwards. A slot changes only when its
    own group starts, because pytest replaces ``run`` there; groups of one slot never overlap.
    The parent is resolved, so no symbolic link (such as macOS's ``/var``) stays in the path.
    """
    parent = Path(tempfile.mkdtemp(prefix="evidence-wiki-groups-")).resolve()
    slots = [parent / str(number) for number in range(1, count + 1)]
    for slot in slots:
        (slot / "tmp").mkdir(parents=True)
    return slots


def discard(parent: Path) -> None:
    """Remove the temporary trees, including directories a test left without write or search permission."""
    def permit(function, path, _error):
        for target in (os.path.dirname(path), path):
            if not os.path.islink(target):
                with contextlib.suppress(OSError):
                    os.chmod(target, 0o700)
        if function in (os.rmdir, os.unlink):
            with contextlib.suppress(OSError):
                function(path)

    # Each pass can open one more level of directories that were not searchable.
    for _ in range(3):
        if not parent.exists():
            return
        shutil.rmtree(parent, onexc=permit)


def run(root: Path, output: Path, label: str, targets: list[str], *, coverage: bool = False,
        collect: bool = False, timeout: float = 1800, grace: float = TIMEOUT_GRACE,
        cancelled: threading.Event | None = None, slot: Path | None = None) -> dict:
    log, record = output / f"{label}.log", output / f"{label}.json"
    command = [sys.executable, "-m"]
    command += ["coverage", "run", "-m", "pytest"] if coverage else ["pytest"]
    command += ["-q", "--tb=short", "-p", "tools._suite_plugin"]
    if slot is not None:
        command.append(f"--basetemp={slot / 'run'}")
    if collect:
        command.append("--collect-only")
    else:
        command.append(f"--junitxml={output / (label + '.xml')}")
    arguments = output / f"{label}.args"
    arguments.write_text("\n".join(targets) + "\n", encoding="utf-8", newline="\n")
    command.append("@" + str(arguments))
    environment = dict(os.environ, EVIDENCE_WIKI_SUITE_RECORD=str(record))
    environment["PYTHONPATH"] = os.pathsep.join((str(root), str(root / "src"), environment.get("PYTHONPATH", "")))
    if slot is not None:
        environment["TMPDIR"] = str(slot / "tmp")
    started = time.perf_counter()
    cleanup = None
    with log.open("w", encoding="utf-8", newline="\n") as stream:
        process = subprocess.Popen(command, cwd=root, env=environment, stdout=stream,  # noqa: S603 - explicit pytest argv.
                                   stderr=subprocess.STDOUT)
        try:
            code = process.wait(timeout=timeout) if cancelled is None else _wait(process, timeout, cancelled)
        except subprocess.TimeoutExpired:
            code = 124
            cleanup = stop_process_tree(process, grace)
        except BaseException:
            stop_process_tree(process, grace)
            raise
    result = {"label": label, "command": command, "exit_code": code,
              "seconds": time.perf_counter() - started, "log": str(log), "record": str(record)}
    if cleanup is not None:
        result["timeout_cleanup"] = cleanup
        if cleanup["survivors"] is None or cleanup["survivors"]:
            print(f"{label}: timeout cleanup left {cleanup['survivors'] or 'an unknown process set'}", flush=True)
    if record.is_file():
        result["result"] = json.loads(record.read_text(encoding="utf-8"))
    else:
        result["missing_record"] = "process did not finish; inspect retained log"
    print(f"{label}: exit {code}, {result['seconds']:.2f}s\n", end="", flush=True)
    return result


def run_selected(root: Path, output: Path, planned: list[list[str]], selected: list[int], finished, *,
                 workers: int, assignment: str, coverage: bool, timeout: float, slots: list[Path]) -> None:
    """Run the selected groups and hand every result to ``finished`` on this thread.

    A group takes a free slot for its whole process; at most ``workers`` run, so one is free.
    """
    free: SimpleQueue[Path] = SimpleQueue()
    for slot in slots:
        free.put(slot)

    def one(number, cancelled=None):
        slot = free.get_nowait()
        try:
            return run(root, output, f"group-{number:03}", planned[number - 1], coverage=coverage, timeout=timeout,
                       cancelled=cancelled, slot=slot)
        finally:
            free.put(slot)

    if workers == 1:
        for number in selected:
            finished(number, one(number))
        return
    order = selected
    if assignment == "balanced":
        seconds = group_seconds(root, planned)
        order = sorted(selected, key=lambda number: (-seconds[number - 1], number))
    solo = [number for number in order if is_solo(planned[number - 1])]
    cancelled = threading.Event()
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        pending = {pool.submit(one, number, cancelled): number for number in order if number not in solo}
        for future in as_completed(pending):
            finished(pending[future], future.result())
    except BaseException:
        cancelled.set()
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    for number in solo:
        finished(number, one(number))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("suite-evidence"))
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--group-size", type=int, default=160)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=1,
                        help="One-based shard; every group belongs to exactly one shard.")
    parser.add_argument("--assignment", choices=ASSIGNMENTS, default="round-robin",
                        help="Place groups on shards in turn, or balance their measured durations.")
    parser.add_argument("--workers", type=int, default=1,
                        help="Groups of this shard that may run side by side; a solo group never has a neighbour.")
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("targets", nargs="*", default=["tests"])
    args = parser.parse_args(argv)
    if args.group_size < 1 or args.timeout <= 0:
        parser.error("group size and timeout must be positive")
    if not 1 <= args.shard_index <= args.shard_count:
        parser.error("shard index must be between 1 and shard count")
    if args.workers < 1:
        parser.error("workers must be positive")
    root, output = args.root.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    slots = temp_slots(args.workers)
    identity = source_identity(root)
    git = shutil.which("git")
    commit = subprocess.run([git, "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False) if git else None  # noqa: S603
    report = {"strategy": "fresh processes; modules, apart from isolated cases, grouped around a target count",
              "limits": ["No complete-suite single-interpreter claim.",
                         "Two combined module orders cover selected shared caches and registries only.",
                         "A module larger than the target runs alone; timeout is per process.",
                         "Listed long-running modules each run alone.",
                         "With several workers, groups of one shard share the machine but no process.",
                         "Each worker keeps its own pytest base and temporary directory."],
              "python": sys.version, "platform": platform.platform(), "source_sha256": identity,
              "runtime": {"system": platform.system(), "machine": platform.machine(),
                          "architecture": "ARM64" if platform.machine().lower() in {"arm64", "aarch64"}
                          else "X64" if platform.machine().lower() in {"x64", "amd64", "x86_64"} else "unsupported",
                          "python": platform.python_version(), "implementation": platform.python_implementation()},
              "expected_python": os.environ.get("EVIDENCE_WIKI_EXPECTED_PYTHON"),
              "shard": {"index": args.shard_index, "count": args.shard_count},
              "assignment": args.assignment, "workers": args.workers,
              "group_size": args.group_size, "targets": args.targets,
              "timeout": args.timeout, "temp_slots": [str(slot) for slot in slots],
              "commit": commit.stdout.strip() if commit is not None and commit.returncode == 0 else None,
              "runner": {key: os.environ[key] for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
                         "RUNNER_OS", "RUNNER_ARCH", "RUNNER_NAME") if key in os.environ},
              "groups": [], "combined_orders": [], "status": "running"}
    manifest = output / "manifest.json"

    def save():
        manifest.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")

    save()
    try:
        if report["expected_python"] and report["expected_python"] != ".".join(map(str, sys.version_info[:3])):
            raise ValueError("Resolved Python patch differs from the expected qualification runtime")
        collected = run(root, output, "collection", args.targets, collect=True, timeout=args.timeout, slot=slots[0])
        report["collection"] = collected
        if collected["exit_code"] or "result" not in collected:
            raise ValueError("collection did not complete")
        nodes = collected["result"]["collected"]
        if not nodes or len(nodes) != len(set(nodes)):
            raise ValueError("collection is empty or has duplicate node identifiers")
        planned = groups(nodes, args.group_size)
        if args.shard_count > len(planned):
            raise ValueError("shard count exceeds the number of test groups")
        failed, rows = False, {}

        def finished(number, row):
            nonlocal failed
            observed = row.get("result", {})
            row["selection_matches"] = observed.get("collected") == planned[number - 1]
            row["execution_complete"] = observed.get("executed") == planned[number - 1]
            failed |= bool(row["exit_code"] or not row["selection_matches"] or not row["execution_complete"])
            rows[number] = row
            report["groups"] = [rows[key] for key in sorted(rows)]
            save()

        selected = assign(root, planned, args.shard_count, args.assignment)[args.shard_index - 1]
        run_selected(root, output, planned, selected, finished, workers=args.workers, assignment=args.assignment,
                     coverage=args.coverage, timeout=args.timeout, slots=slots)
        modules = [name for name in COMBINED_MODULES if any(node.startswith(name + "::") for node in nodes)]
        if args.shard_index == 1 and len(modules) >= 2:
            for label, order in (("combined-forward", modules), ("combined-reverse", modules[::-1])):
                row = run(root, output, label, order, coverage=args.coverage, timeout=args.timeout, slot=slots[0])
                expected = [node for module in order for node in nodes if node.startswith(module + "::")]
                row["selection_matches"] = row.get("result", {}).get("collected") == expected
                row["execution_complete"] = row.get("result", {}).get("executed") == expected
                failed |= bool(row["exit_code"] or not row["selection_matches"] or not row["execution_complete"])
                report["combined_orders"].append(row)
                save()
        report["sources_unchanged"] = source_identity(root) == identity
        report["status"] = "failed" if failed or not report["sources_unchanged"] else "passed"
        return int(report["status"] != "passed")
    except KeyboardInterrupt:
        report.update(status="interrupted", error="Interrupted; partial process logs are retained without pass credit.")
        return 130
    except (OSError, ValueError) as error:
        report.update(status="failed", error=str(error))
        return 1
    finally:
        save()
        discard(slots[0].parent)


if __name__ == "__main__":
    raise SystemExit(main())
