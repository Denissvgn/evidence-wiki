#!/usr/bin/env python3
"""Report a fixed source inventory while retaining raw coverage and attribution limits.

``snapshot`` records the sources before a suite runs. ``report`` reads the data that run left
beside one data file. ``combine`` reads a suite that ran in shards: every directory below
``--parts`` that holds a ``coverage-source.json`` is what one shard left, with its
``suite-evidence/manifest.json`` and raw ``.coverage*`` files. The combined report is complete
only if every expected shard ran these sources and passed the planned tests. Otherwise it says
what is missing, marks its files as incomplete and the command fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from coverage import Coverage, CoverageData
from coverage.exceptions import CoverageException

# Direct script invocation puts tools, rather than the checkout, on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SOURCE_ROOTS = ("src/evidence_wiki", "workspace-template/scripts")
SOURCE_MANIFEST = "coverage-source.json"
SUITE_RECORD = Path("suite-evidence/manifest.json")
LIMITS = (
    "Both views use every canonical Python source, including unexecuted files.",
    "Direct execution credits only exact canonical paths.",
    "Copy aliases are diagnostic only: coverage paths do not prove execution-time copy identity.",
    "Invalid/empty shards are preserved without credit; their producer cause is unestablished.",
    "Coverage measures execution, not correctness; consult the independent suite outcome.",
)
PARTS_LIMIT = "Suite shards ran apart; an exact path counts against the checkout its own shard recorded."


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def source_snapshot(root: Path) -> dict:
    paths = sorted(path for name in SOURCE_ROOTS for path in (root / name).rglob("*.py"))
    if not paths or any(path.is_symlink() for path in paths):
        raise ValueError("canonical inventory is empty or contains a symbolic link")
    commit = subprocess.run(  # noqa: S603 - fixed read-only Git command.
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False,  # noqa: S607
    )
    return {
        "root": str(root),
        "commit": commit.stdout.strip() if commit.returncode == 0 else None,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "sources": {
            path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
        },
    }


def validate_shard(path: Path) -> CoverageData:
    # Inspect a preserved copy read-only: CoverageData can initialize an empty DB.
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as database:
        version = database.execute("SELECT version FROM coverage_schema").fetchall()
        if len(version) != 1:
            raise ValueError("missing coverage schema version; producer cause unestablished")
    data = CoverageData(basename=str(path))
    data.read()
    if not data.has_arcs():
        raise ValueError("no branch data; empty/statement-only shard receives no credit")
    if not data.measured_files():
        raise ValueError("empty branch shard; producer cause unestablished")
    return data


def new_manifest(snapshot: dict, selected_pattern: str, limits: tuple[str, ...]) -> dict:
    return {
        "source_snapshot": snapshot,
        "python": platform.python_version(),
        "coverage_version": __import__("coverage").__version__,
        "selected_pattern": selected_pattern,
        "shards": [],
        "reports": {},
        "limits": list(limits),
    }


def data_files(data_file: Path) -> list[Path]:
    selected = sorted(path for path in data_file.parent.glob(data_file.name + ".*") if path.is_file())
    if data_file.is_file():
        selected.insert(0, data_file)
    return selected


def preserve(output: Path, manifest: dict, selected: list[Path]) -> None:
    """Copy every selected file and record its identity before any of them is loaded."""
    raw = output / "raw"
    raw.mkdir()
    for number, path in enumerate(selected):
        copied = raw / f"{number:05d}.coverage"
        shutil.copyfile(path, copied)
        manifest["shards"].append({
            "path": str(path), "preserved": str(copied.relative_to(output)),
            "sha256": hashlib.sha256(copied.read_bytes()).hexdigest(),
            "status": "unread", "size_bytes": copied.stat().st_size,
        })


def aggregate(root: Path, output: Path, manifest: dict, sources: dict, measured_roots: list[Path]) -> dict:
    """Credit each readable file that has no exclusion yet. ``measured_roots`` names where each one ran."""
    scripts = {Path(path).name: str(root / path) for path in sources if path.startswith("workspace-template/scripts/")}
    here = {measured: {str(measured / path): str(root / path) for path in sources} for measured in set(measured_roots)}
    views = {name: CoverageData(basename=str(output / f"{name}.coverage")) for name in ("direct", "with-copy-aliases")}
    for data in views.values():
        data.add_arcs({})
    for entry, measured_root in zip(manifest["shards"], measured_roots, strict=True):
        if entry["status"] == "excluded":
            continue
        try:
            data = validate_shard(output / entry["preserved"])
        except (CoverageException, sqlite3.Error, ValueError, OSError) as error:
            entry.update(status="excluded", reason=str(error))
            continue
        direct, aliases, exact, excluded = {}, {}, [], []
        for path in sorted(data.measured_files()):
            arcs = data.arcs(path) or []
            target = here[measured_root].get(path)
            if target:
                exact.append(path)
                direct[target] = arcs
                aliases.setdefault(target, []).extend(arcs)
            elif Path(path).parent.name == "scripts" and Path(path).name in scripts:
                aliases.setdefault(scripts[Path(path).name], []).extend(arcs)
            else:
                excluded.append(path)
        views["direct"].add_arcs(direct)
        views["with-copy-aliases"].add_arcs(aliases)
        entry.update(status="included", direct_paths=exact, excluded_paths=excluded,
                     copy_paths=sorted(set(data.measured_files()) - set(exact) - set(excluded)))
    manifest["readable_shards"] = sum(entry["status"] == "included" for entry in manifest["shards"])
    manifest["excluded_shards"] = len(manifest["shards"]) - manifest["readable_shards"]
    return views


def render(root: Path, output: Path, manifest: dict, views: dict, sources: dict, incomplete: list[str]) -> None:
    """Write both views over every canonical source. An incomplete report says so in its names and pages."""
    morfs = sorted(str(root / path) for path in sources)
    notice = ""
    if incomplete:
        notice = "INCOMPLETE: this report does not cover the whole default suite.\n" + "".join(
            f"- {reason}\n" for reason in incomplete) + "\n"
    for label, data in views.items():
        data.write()
        report_dir = output / (f"incomplete-{label}" if incomplete else label)
        report_dir.mkdir()
        coverage = Coverage(data_file=data.data_filename(), config_file=False, branch=True)
        coverage.load()
        with (report_dir / "coverage.txt").open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(notice)
            coverage.report(morfs=morfs, file=stream, show_missing=True, skip_empty=False)
        coverage.xml_report(morfs=morfs, outfile=str(report_dir / "coverage.xml"))
        coverage.html_report(morfs=morfs, directory=str(report_dir / "html"),
                             title="INCOMPLETE coverage report" if incomplete else None)
        coverage.json_report(morfs=morfs, outfile=str(report_dir / "coverage.json"))
        manifest["reports"][label] = json.loads((report_dir / "coverage.json").read_text(encoding="utf-8"))["totals"]
    for field in ("num_statements", "num_branches"):
        if manifest["reports"]["direct"][field] != manifest["reports"]["with-copy-aliases"][field]:
            raise ValueError(f"coverage views have different {field} denominators")
    if source_snapshot(root)["sources"] != sources:
        raise ValueError("canonical sources changed during reporting")


def generate_reports(root: Path, data_file: Path, output: Path, snapshot: dict) -> dict:
    """Preserve selected shards before filtering; never combine or consume originals."""
    output.mkdir(parents=True, exist_ok=False)
    manifest = new_manifest(snapshot, str(data_file) + ".*", LIMITS)
    manifest_path = output / "manifest.json"
    write_json(manifest_path, manifest)
    try:
        selected = data_files(data_file)
        # Complete preservation and selection identity precede any data loading.
        preserve(output, manifest, selected)
        write_json(manifest_path, manifest)
        current = source_snapshot(root)
        if snapshot.get("root") != str(root) or snapshot.get("sources") != current["sources"]:
            raise ValueError("canonical sources changed or inventory differs from the pre-execution snapshot")
        views = aggregate(root, output, manifest, snapshot["sources"], [root] * len(selected))
        write_json(manifest_path, manifest)
        if not manifest["readable_shards"]:
            raise ValueError("no readable branch shards; inspect raw files and shard dispositions")
        render(root, output, manifest, views, snapshot["sources"], [])
        manifest["status"] = "reported"
    except Exception as error:
        manifest.update(status="failed", error=str(error))
        raise
    finally:
        write_json(manifest_path, manifest)
    return manifest


def read_part(parts: Path, directory: Path, shard_count: int) -> dict:
    """Read what one suite shard left. What cannot be read is reported, never assumed."""
    part = {"part": directory.relative_to(parts).as_posix(), "index": None, "planned_shards": None,
            "suite_status": None, "failed_groups": [], "snapshot": None, "problems": []}
    try:
        snapshot = json.loads((directory / SOURCE_MANIFEST).read_text(encoding="utf-8"))
        part["snapshot"] = {key: snapshot[key] for key in ("root", "commit", "sources")}
    except (OSError, ValueError, KeyError, TypeError) as error:
        part["problems"].append(f"unreadable source snapshot: {type(error).__name__}: {error}")
    try:
        record = json.loads((directory / SUITE_RECORD).read_text(encoding="utf-8"))
        index, part["planned_shards"] = record["shard"]["index"], record["shard"]["count"]
        part["index"] = index if type(index) is int and 1 <= index <= shard_count else None
        part["suite_status"] = record["status"]
        part["failed_groups"] = [
            row["label"] for row in (*record["groups"], *record["combined_orders"])
            if row["exit_code"] or not row["selection_matches"] or not row["execution_complete"]
        ]
    except (OSError, ValueError, KeyError, TypeError) as error:
        part["problems"].append(f"unreadable suite record: {type(error).__name__}: {error}")
    return part


def combine_reports(root: Path, parts: Path, output: Path, *, shard_count: int, run_id: str, platforms: list[str],
                    group_size: int = 160, python_patches: dict[str, str] | None = None,
                    assignment: str = "round-robin") -> dict:
    """One report from the shards of one suite run; its status is ``incomplete`` unless all of them count."""
    from tools.verify_test_shards import verify  # Only a sharded suite has a plan to check.

    snapshot = source_snapshot(root)
    output.mkdir(parents=True, exist_ok=False)
    manifest = new_manifest(snapshot, f"{parts}/**/.coverage*", (*LIMITS, PARTS_LIMIT))
    manifest.update(expected_suite_shards=shard_count, suite_shards=[], suite_verification=None, incomplete=[])
    manifest_path = output / "manifest.json"
    write_json(manifest_path, manifest)
    reasons = manifest["incomplete"]
    try:
        directories = sorted(path.parent for path in parts.rglob(SOURCE_MANIFEST))
        found = [read_part(parts, directory, shard_count) for directory in directories]
        indices = [part["index"] for part in found]
        for number in range(1, shard_count + 1):
            if number not in indices:
                reasons.append(f"suite shard {number} is missing")
            elif indices.count(number) > 1:
                reasons.append(f"suite shard {number} has more than one part")
        selected, measured_roots, exclusions = [], [], []
        for directory, part in zip(directories, found, strict=True):
            name = f"suite shard {part['index']}" if part["index"] else f"part {part['part']}"
            reasons.extend(f"{name}: {problem}" for problem in part["problems"])
            recorded = part["snapshot"]
            refusal = None
            if part["index"] is None:
                refusal = "no suite record names its shard"
            elif recorded is None or (recorded["commit"], recorded["sources"]) != (snapshot["commit"],
                                                                                    snapshot["sources"]):
                refusal = "it did not measure this commit and these sources"
            part["refusal"] = refusal
            if refusal:
                reasons.append(f"{name}: {refusal}, so its data gets no credit")
            if part["index"] is not None and part["planned_shards"] != shard_count:
                reasons.append(f"{name}: it was planned as one of {part['planned_shards']} shards")
            if part["suite_status"] not in (None, "passed"):
                failed = f"; failed: {', '.join(part['failed_groups'])}" if part["failed_groups"] else ""
                reasons.append(f"{name}: its tests did not pass (status {part['suite_status']}{failed})")
            files = sorted(path for path in directory.glob(".coverage*")
                           if path.is_file() and (path.name == ".coverage" or path.name.startswith(".coverage.")))
            selected.extend(files)
            measured_roots.extend([Path(recorded["root"]) if recorded else root] * len(files))
            exclusions.extend([(part, refusal)] * len(files))
        preserve(output, manifest, selected)
        for entry, (part, refusal) in zip(manifest["shards"], exclusions, strict=True):
            entry["suite_shard"] = part["index"]
            if refusal:
                entry.update(status="excluded", reason=refusal)
        write_json(manifest_path, manifest)
        views = aggregate(root, output, manifest, snapshot["sources"], measured_roots)
        for part in found:
            entries = [entry for entry, (owner, _) in zip(manifest["shards"], exclusions, strict=True) if owner is part]
            readable = sum(entry["status"] == "included" for entry in entries)
            if not part["refusal"] and not readable:
                reasons.append(f"suite shard {part['index']}: it left no readable branch data")
            manifest["suite_shards"].append({
                **{key: part[key] for key in ("part", "index", "suite_status", "failed_groups", "problems")},
                "data_files": len(entries), "readable_data_files": readable,
            })
        try:
            manifest["suite_verification"] = verify(
                root, parts, commit=snapshot["commit"], run_id=run_id, platforms=platforms, shard_count=shard_count,
                group_size=group_size, python_patches=python_patches, assignment=assignment)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            reasons.append(f"suite verification failed: {type(error).__name__}: {error}")
        write_json(manifest_path, manifest)
        if not manifest["readable_shards"]:
            raise ValueError("no readable branch shards; " + "; ".join(reasons))
        render(root, output, manifest, views, snapshot["sources"], reasons)
        manifest["status"] = "incomplete" if reasons else "reported"
    except Exception as error:
        manifest.update(status="failed", error=str(error))
        raise
    finally:
        write_json(manifest_path, manifest)
    return manifest


def summary(manifest: dict) -> str:
    """The status, what is missing and the totals, for a job log."""
    lines = [f"Coverage report: {manifest['status']}"]
    lines += [f"- {reason}" for reason in manifest.get("incomplete", [])]
    for label, totals in manifest["reports"].items():
        lines.append(f"{label}: {totals['covered_lines']}/{totals['num_statements']} lines, "
                     f"{totals['covered_branches']}/{totals['num_branches']} branches, "
                     f"{totals['percent_covered']:.2f}% combined")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "report", "combine"))
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--source-manifest", type=Path)
    parser.add_argument("--data-file", type=Path, default=Path(".coverage"))
    parser.add_argument("--output", type=Path, default=Path("coverage-evidence"))
    combine = parser.add_argument_group("combine", "what every shard of the suite run must have done")
    combine.add_argument("--parts", type=Path)
    combine.add_argument("--shard-count", type=int)
    combine.add_argument("--run-id")
    combine.add_argument("--platform", action="append", dest="platforms", metavar="OS/ARCH/PYTHON")
    combine.add_argument("--python-patch", action="append", metavar="OS/ARCH/PYTHON=PATCH")
    combine.add_argument("--group-size", type=int, default=160)
    combine.add_argument("--assignment", default="round-robin")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == "combine":
        if not (args.parts and args.shard_count and args.run_id and args.platforms):
            parser.error("combine needs --parts, --shard-count, --run-id and --platform")
        if args.shard_count < 1:
            parser.error("shard count must be positive")
    elif not args.source_manifest:
        parser.error(f"{args.action} needs --source-manifest")
    try:
        root = args.root.resolve()
        if args.action == "snapshot":
            write_json(args.source_manifest, source_snapshot(root))
            return 0
        if args.action == "report":
            manifest = generate_reports(root, args.data_file.resolve(), args.output.resolve(),
                                        json.loads(args.source_manifest.read_text(encoding="utf-8")))
        else:
            patches = None
            if args.python_patch is not None:
                patches = dict(value.split("=", 1) for value in args.python_patch)
            manifest = combine_reports(
                root, args.parts.resolve(), args.output.resolve(), shard_count=args.shard_count, run_id=args.run_id,
                platforms=args.platforms, group_size=args.group_size, python_patches=patches,
                assignment=args.assignment)
    except (OSError, ValueError, CoverageException) as error:
        print(f"Coverage evidence failed: {error}", file=sys.stderr)
        return 1
    print(summary(manifest))
    return 0 if manifest["status"] == "reported" else 1


if __name__ == "__main__":
    raise SystemExit(main())
