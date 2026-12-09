"""A vector retired because its code moved into a core stem lives on, unchanged, in that stem's file.

Guards, guard removal and executed lines are tied to one source file, so a stem whose code
moved into a ``_core_*`` stem cannot capture that code's vectors again. They move with the
code: the core stem's file holds each one under the same id, and the old stem retires it with
the reason ``moved to <core stem> ...``. The ledger keeps the sha256 of the retired line, so
the new line must hash to exactly that value. Nothing is mapped between the two: a vector
whose line a move would change is not a moved vector.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests import _conformance as conformance

#: The reason of a retire entry for a vector that moved with its code, naming the core stem it moved to.
MOVED = re.compile(r"moved to (_core_[a-z0-9_]+) ")


def moved_entries(vector_dir: Path) -> list[tuple[str, dict]]:
    """Every retire entry, in every vector file, whose reason says the vector moved to a core stem."""
    return [(path.stem, entry) for path in sorted(vector_dir.glob("*.json"))
            for entry in conformance.ledger_of(path.read_bytes())
            if entry["action"] == "retire" and MOVED.match(entry["reason"])]


def moved_problems(vector_dir: Path) -> list[str]:
    """Each moved vector that is missing from its core stem's file, or whose line there is not the retired one."""
    problems, files = [], {}
    for stem, entry in moved_entries(vector_dir):
        core = MOVED.match(entry["reason"]).group(1)
        path = vector_dir / f"{core}.json"
        if core not in files:
            files[core] = conformance.vector_lines(path.read_bytes()) if path.is_file() else None
        lines = files[core]
        where = f"{stem} retires {entry['id']} as moved to {core}"
        if lines is None:
            problems.append(f"{where}, which has no vector file")
        elif entry["id"] not in lines:
            problems.append(f"{where}, whose vector file has no vector with that id")
        elif conformance.line_sha256(lines[entry["id"]]) != entry["previous_sha256"]:
            problems.append(f"{where}, where its line is not the one retired (sha256 "
                            f"{conformance.line_sha256(lines[entry['id']])}, retired {entry['previous_sha256']})")
    return problems


def test_some_vectors_have_moved():
    # Without this a reason worded otherwise, or a pattern that matches none, would leave the check below empty.
    assert {stem for stem, _ in moved_entries(conformance.VECTOR_DIR)} >= {"_evidence_revision"}


def test_each_moved_vector_is_the_retired_line_in_its_core_stem():
    assert moved_problems(conformance.VECTOR_DIR) == []
