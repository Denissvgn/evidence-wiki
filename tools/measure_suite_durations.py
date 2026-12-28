#!/usr/bin/env python3
"""Derive the per-module durations that balance suite shards from retained suite diagnostics.

Download the ``suite-diagnostics-*`` artifacts of several complete runs and pass their
directories. Each module keeps the median of its runs on its slowest platform, and so does each
case that forms a group of its own. The numbers only place groups on shards and order them; an
outdated file costs balance, never coverage.

The committed file is measured from the Linux shards alone (the ``*-Linux-*`` directories). Its
numbers place the macOS shards about as well as slower macOS times would, while macOS times
would overstate most Linux modules.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.run_test_groups import DURATIONS, ROOT, unit_of  # noqa: E402


def module_seconds(manifest: Path) -> tuple[str, dict[str, float]]:
    """Sum the reported phases of every test by module or isolated case for one completed shard."""
    report = json.loads(manifest.read_text(encoding="utf-8"))
    if report["status"] != "passed":
        raise ValueError(f"{manifest}: only passed shards measure complete modules")
    totals: dict[str, float] = defaultdict(float)
    for row in report["groups"]:
        progress = manifest.parent / f"{row['label']}.progress.jsonl"
        for line in progress.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event["event"] == "report":
                totals[unit_of(event["nodeid"])] += event["seconds"]
    return report["runtime"]["system"], totals


def measure(directories: list[Path]) -> dict:
    observed: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    tests: set[str] = set()
    for directory in directories:
        manifests = sorted(directory.rglob("manifest.json"))
        if not manifests:
            raise ValueError(f"{directory}: no suite manifest")
        for manifest in manifests:
            system, totals = module_seconds(manifest)
            for module, seconds in totals.items():
                observed[system][module].append(seconds)
            tests.update(json.loads(manifest.read_text(encoding="utf-8"))["collection"]["result"]["collected"])
    medians = [{module: statistics.median(values) for module, values in modules.items()} for modules in observed.values()]
    modules = {module: round(max(row.get(module, 0.0) for row in medians), 1)
               for module in sorted({module for row in medians for module in row})}
    return {"schema_version": "suite-durations/v1",
            "unmeasured_test_seconds": round(sum(modules.values()) / len(tests), 2), "modules": modules}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / DURATIONS)
    args = parser.parse_args(argv)
    try:
        document = measure(args.evidence)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Suite durations were not measured: {error}", file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{args.output}: {len(document['modules'])} modules, {sum(document['modules'].values()) / 60:.0f} minutes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
