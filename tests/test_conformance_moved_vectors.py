"""Vectors that a move of code into a core stem changed are the lines they replace, but for what the move changed.

Guards, guard removal and executed lines are tied to one source file, so a stem whose code
moved into a ``_core_*`` stem cannot capture that code's vectors again. They move with the
code: the core stem's file holds each one under the same id, and the old stem retires it with
a reason that starts ``moved to <core stem> with the code it covers``, followed by nothing or by
``; ``. A vector the old stem keeps, whose guard named a line that moved, is restated with a
reason that starts ``guards changed when code moved to <core stem>: ``.

The ledger keeps the sha256 of the line each entry replaced. A reason may record what the
move changed in the line, as JSON after ``; guards were `` and, if the backstops changed too,
after ``; backstops were ``. The replaced line is then rebuilt from the current one by putting
back exactly those fields, and must hash to the recorded sha256. A moved vector whose reason
records nothing must be the retired line byte for byte, and a restatement must record what
changed.

An entry is compared only while the line it accounts for is the current one: once the file
that holds the vector now has a later ledger entry for the same id (the core stem restates or
retires a moved vector, or the old stem restates or retires a restated one again), that later
entry answers for the line, and the earlier one is not checked any further.

A vector moved when its stem excludes the vector's target as ``defined-in: <core stem>`` and
that core stem's vector file holds its id. Its retire entry must then use the moved format and
name that core stem, so a moved vector cannot leave its old stem under a reason this check does
not read. An id that only coincides with one in a core file is not a move.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from tests import _conformance as conformance

#: The reason of a retire entry for a vector that moved with its code, naming the core stem it moved to.
MOVED = re.compile(r"moved to (_core_[a-z0-9_]+) with the code it covers(?:; |\Z)")
#: The reason of a restate entry for a vector whose guard named code that moved into a core stem.
RESTATED = re.compile(r"guards changed when code moved to (_core_[a-z0-9_]+): ")
GUARDS, BACKSTOPS = "; guards were ", "; backstops were "


def sites(value: object, field: str) -> list:
    if type(value) is not list or not all(type(item) is list and len(item) == 2 and type(item[0]) is str
                                          and (item[1] is None or type(item[1]) is int) for item in value):
        raise ValueError(f"{field} are recorded as a list of [fragment, occurrence], not {value!r}")
    return value


def recorded_fields(reason: str) -> dict[str, list]:
    """The fields of the replaced line that ``reason`` records, as stored there: ``[[fragment, occurrence], ...]``.

    The guards come first, after the reason's own words; the backstops, if recorded, directly after them, and
    nothing follows.
    """
    _, found, rest = reason.partition(GUARDS)
    if not found:
        if BACKSTOPS in reason:
            raise ValueError("backstops are recorded only after the guards")
        return {}
    decoder = json.JSONDecoder()
    guards, end = decoder.raw_decode(rest)
    fields, rest = {"guards": sites(guards, "guards")}, rest[end:]
    if rest.startswith(BACKSTOPS):
        backstops, end = decoder.raw_decode(rest, len(BACKSTOPS))
        fields["backstops"], rest = sites(backstops, "backstops"), rest[end:]
    if rest:
        raise ValueError(f"text after the recorded fields: {rest!r}")
    return fields


def rebuilt(line: str, fields: dict[str, list]) -> str:
    """``line`` with exactly ``fields`` put back, in the layout every vector line has."""
    vector = json.loads(line)
    if conformance.canonical(vector) != line:
        raise ValueError("the line does not read back to itself")
    vector.update(fields)
    return conformance.canonical(vector)


#: Per stem: its ledger, its vector lines by id, and the names its function list excludes, with their reasons.
Files = dict[str, tuple[list[dict], dict[str, str], dict[str, str]]]


def vector_files(vector_dir: Path) -> Files:
    """Each vector file's ledger, vector lines and exclusions, by stem."""
    files = {}
    for path in sorted(vector_dir.glob("*.json")):
        raw = path.read_bytes()
        files[path.stem] = (conformance.ledger_of(raw), conformance.vector_lines(raw),
                            json.loads(raw)["surface"]["excluded"])
    return files


def ledger_entries(files: Files) -> list[tuple[str, dict, str]]:
    """Every entry a move into a core stem accounts for: (stem, entry, the stem whose file holds the line now).

    An entry is left out once the file that holds the vector has a later entry for the same id.
    """
    entries = []
    for stem, (ledger, _, _) in files.items():
        for index, entry in enumerate(ledger):
            moved, restated = MOVED.match(entry["reason"]), RESTATED.match(entry["reason"])
            if entry["action"] == "retire" and moved:
                holder = moved.group(1)
                later = files[holder][0] if holder in files else []
            elif entry["action"] == "restate" and restated:
                holder, later = stem, ledger[index + 1:]
            else:
                continue
            if not any(other["id"] == entry["id"] for other in later):
                entries.append((stem, entry, holder))
    return entries


def unread_retirements(files: Files) -> list[str]:
    """Retire entries of moved vectors whose reason is not a move to the core stem the name moved to.

    A vector moved when its stem excludes the vector's target as ``defined-in: <core stem>`` and that core
    stem's file holds the vector's id. Its retire reason must then be a move that names that core stem. An
    id that only coincides with one of a core file's, in a stem that does not say the name moved there, is
    no move and is not looked at here.
    """
    problems = []
    for stem, (ledger, _, excluded) in files.items():
        for entry in ledger:
            if entry["action"] != "retire":
                continue
            category, _, text = excluded.get(entry["id"].split(":")[0], "").partition(": ")
            owner = text.split(" ")[0]
            if category != "defined-in" or not owner.startswith("_core_") or owner == stem \
                    or entry["id"] not in files.get(owner, ([], {}, {}))[1]:
                continue
            moved = MOVED.match(entry["reason"])
            if moved is None or moved.group(1) != owner:
                problems.append(f"{stem} retires {entry['id']}, whose target it excludes as defined-in {owner}, "
                                f"which holds that id, with a reason that does not start 'moved to {owner} with the "
                                f"code it covers': {entry['reason']!r}")
    return problems


def moved_problems(vector_dir: Path) -> list[str]:
    """Each entry whose current line, with what its reason records put back, is not the line it replaced."""
    files = vector_files(vector_dir)
    problems = unread_retirements(files)
    for stem, entry, holder in ledger_entries(files):
        where = (f"{stem} retires {entry['id']} as moved to {holder}" if entry["action"] == "retire"
                 else f"{stem} restates {entry['id']}")
        if holder not in files:
            problems.append(f"{where}, which has no vector file")
            continue
        lines = files[holder][1]
        if entry["id"] not in lines:
            problems.append(f"{where}, whose vector file has no vector with that id")
            continue
        try:
            fields = recorded_fields(entry["reason"])
            if entry["action"] == "restate" and not fields:
                raise ValueError("a restatement for code that moved records the guards it replaced")
            line = rebuilt(lines[entry["id"]], fields)
        except ValueError as error:
            problems.append(f"{where}: {error}")
            continue
        if conformance.line_sha256(line) != entry["previous_sha256"]:
            problems.append(f"{where}, where its line" + (" with the recorded fields put back" if fields else "")
                            + f" is not the one replaced (sha256 {conformance.line_sha256(line)}, replaced "
                            f"{entry['previous_sha256']})")
    return problems


def test_some_vectors_have_moved():
    # Without this a reason worded otherwise, or a pattern that matches none, would leave the check below empty.
    accounted = {(stem, entry["action"]) for stem, entry, _ in ledger_entries(vector_files(conformance.VECTOR_DIR))}
    assert accounted >= {("_evidence_revision", "retire"), ("_evidence_authority", "retire"),
                         ("_evidence_authority", "restate"), ("_strict_contract", "retire"),
                         ("_strict_contract", "restate")}


def test_each_moved_or_restated_vector_is_the_line_it_replaced():
    assert moved_problems(conformance.VECTOR_DIR) == []
