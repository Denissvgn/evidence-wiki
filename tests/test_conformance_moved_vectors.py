"""Vectors that a move of code into a core stem changed are the lines they replace, but for what the move changed.

Guards, guard removal and executed lines are tied to one source file, so a stem whose code
moved into a ``_core_*`` stem cannot capture that code's vectors again. They move with the
code: the core stem's file holds each one under the same id, and the old stem retires it with
a reason that starts ``moved to <core stem> with the code it covers``, followed by nothing or by
``; ``. A vector the old stem keeps, whose guard named a line that moved, is restated with a
reason that starts ``guards changed when code moved to <core stem>: ``.

The ledger keeps the sha256 of the line each entry replaced. A reason may record what the
move changed in the line, as JSON after ``; guards were `` and, if the backstops changed too,
after ``; backstops were ``. A moved refusal whose class the old stem exposed and the core stem
does not records the reference it had, last, after ``; raises was ``. The replaced line is then
rebuilt from the current one by putting back exactly those fields, and must hash to the recorded
sha256. A moved vector whose reason records nothing must be the retired line byte for byte, and
a restatement must record what changed.

An entry is compared only while the line it accounts for is the current one: once the file
that holds the vector now has a later ledger entry for the same id (the core stem restates or
retires a moved vector, or the old stem restates or retires a restated one again), that later
entry answers for the line, and the earlier one is not checked any further. A core stem's entry
may instead be about a vector of its own that had the same id before the move. So a move that
records nothing is left out only if a core stem's entry replaced the very line that moved.

A vector moved when its stem excludes the vector's target as ``defined-in: <core stem>`` and
that core stem's vector file holds its id. Its retire entry must then use the moved format and
name that core stem, so a moved vector cannot leave its old stem under a reason this check does
not read. An id that only coincides with one in a core file is not a move.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tests import _conformance as conformance

#: The reason of a retire entry for a vector that moved with its code, naming the core stem it moved to.
MOVED = re.compile(r"moved to (_core_[a-z0-9_]+) with the code it covers(?:; |\Z)")
#: The reason of a restate entry for a vector whose guard named code that moved into a core stem.
RESTATED = re.compile(r"guards changed when code moved to (_core_[a-z0-9_]+): ")
GUARDS, BACKSTOPS, RAISES = "; guards were ", "; backstops were ", "; raises was "


def sites(value: object, field: str) -> list:
    if type(value) is not list or not all(type(item) is list and len(item) == 2 and type(item[0]) is str
                                          and (item[1] is None or type(item[1]) is int) for item in value):
        raise ValueError(f"{field} are recorded as a list of [fragment, occurrence], not {value!r}")
    return value


def recorded_fields(reason: str) -> dict[str, list | str]:
    """The fields of the replaced line that ``reason`` records, as stored there.

    The guards, ``[[fragment, occurrence], ...]``, come first, after the reason's own words; the backstops, if
    recorded, directly after them; the class reference of the refusal, if recorded, last, and nothing follows.
    """
    decoder = json.JSONDecoder()
    starts = [reason.find(mark) for mark in (GUARDS, BACKSTOPS, RAISES) if mark in reason]
    if not starts:
        return {}
    fields, rest = {}, reason[min(starts):]
    if rest.startswith(GUARDS):
        guards, end = decoder.raw_decode(rest, len(GUARDS))
        fields["guards"], rest = sites(guards, "guards"), rest[end:]
        if rest.startswith(BACKSTOPS):
            backstops, end = decoder.raw_decode(rest, len(BACKSTOPS))
            fields["backstops"], rest = sites(backstops, "backstops"), rest[end:]
    elif rest.startswith(BACKSTOPS):
        raise ValueError("backstops are recorded only after the guards")
    if rest.startswith(RAISES):
        raises, end = decoder.raw_decode(rest, len(RAISES))
        if type(raises) is not str or not raises.startswith("stem."):
            raise ValueError(f"raises is recorded as the class reference stem.X the line had, not {raises!r}")
        fields["raises"], rest = raises, rest[end:]
    if rest:
        raise ValueError(f"text after the recorded fields: {rest!r}")
    return fields


def rebuilt(line: str, fields: dict[str, list | str]) -> str:
    """``line`` with exactly ``fields`` put back, in the layout every vector line has.

    A recorded class reference replaces the refusal's own, and only for a class of the same name that the core
    stem does not expose. Name and bases are all this compares; that the class is the one recorded is for the
    replay of the vector, which compares the class the stem raises.
    """
    vector = json.loads(line)
    if conformance.canonical(vector) != line:
        raise ValueError("the line does not read back to itself")
    fields = dict(fields)
    raises = fields.pop("raises", None)
    if raises is not None:
        refusal = vector["expect"].get("refusal")
        if refusal is None:
            raise ValueError("a class reference is recorded for a vector that is no refusal")
        current = refusal["class"]
        if current.startswith(("stem.", "stem-private.", "builtins.")) or current.rsplit(".", 1)[1] != raises.removeprefix("stem."):
            raise ValueError(f"the refusal names {current}, which is not {raises} found elsewhere")
        refusal["class"] = refusal["mro"][0] = raises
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

    An entry is left out once the file that holds the vector has a later entry for the same id. For a move
    that records nothing, that entry must have replaced the line that moved: one with another previous hash
    replaced a vector the core stem had under that id, and says nothing about the moved one. Where the move
    changed the line, the moved line's hash is not known here, and any entry of the core stem counts.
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
            later = [other for other in later if other["id"] == entry["id"]]
            if entry["action"] == "retire" and not recorded_fields(entry["reason"]):
                later = [other for other in later if other["previous_sha256"] == entry["previous_sha256"]]
            if not later:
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


def moved_problems(files: Files) -> list[str]:
    """Each entry whose current line, with what its reason records put back, is not the line it replaced."""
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
            if entry["action"] == "restate" and "guards" not in fields:
                raise ValueError("a restatement for code that moved records the guards it replaced")
            if entry["action"] == "restate" and "raises" in fields:
                raise ValueError("a vector its own stem keeps has the same class reference; only a move records one")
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
    assert moved_problems(vector_files(conformance.VECTOR_DIR)) == []


def refusal_line(reference: str, **changes) -> str:
    refusal = {"class": reference, "mro": [reference, "builtins.ValueError"], "args": ["x"], "message": "x"} | changes
    return conformance.canonical({"id": "f:case", "guards": [["a", None]], "expect": {"refusal": refusal}})


def test_a_recorded_class_reference_rebuilds_the_line_it_replaced():
    fields = recorded_fields('moved to _core_x with the code it covers; raises was "stem.Invalid"')
    assert fields == {"raises": "stem.Invalid"}
    assert rebuilt(refusal_line("_other.Invalid"), fields) == refusal_line("stem.Invalid")
    both = recorded_fields('moved to _core_x with the code it covers; guards were [["b", 1]]; raises was "stem.Invalid"')
    assert both == {"guards": [["b", 1]], "raises": "stem.Invalid"}


def test_a_recorded_class_reference_hides_no_other_change():
    # The message, the bases and the arguments are compared as they are.
    for changes in ({"message": "y"}, {"args": ["y"]}, {"mro": ["_other.Invalid", "builtins.TypeError"]}):
        assert rebuilt(refusal_line("_other.Invalid", **changes), {"raises": "stem.Invalid"}) != refusal_line("stem.Invalid")


@pytest.mark.parametrize("current", ["_other.Different", "stem.Invalid", "stem-private.Invalid", "builtins.Invalid"])
def test_a_recorded_class_reference_is_for_the_same_class_name_found_elsewhere(current):
    with pytest.raises(ValueError, match="found elsewhere"):
        rebuilt(refusal_line(current), {"raises": "stem.Invalid"})


def test_a_recorded_class_reference_needs_a_refusal():
    line = conformance.canonical({"id": "f:case", "expect": {"value": None}})
    with pytest.raises(ValueError, match="no refusal"):
        rebuilt(line, {"raises": "stem.Invalid"})


@pytest.mark.parametrize("recorded", ['; raises was "builtins.ValueError"', "; raises was 5", '; raises was "stem.A"; guards were []',
                                      '; backstops were []; raises was "stem.A"', '; raises was "stem.A" and more'])
def test_a_class_reference_recorded_otherwise_is_refused(recorded):
    with pytest.raises(ValueError):
        recorded_fields("moved to _core_x with the code it covers" + recorded)


MOVE = "moved to _core_x with the code it covers"


def ledger_entry(action: str, reason: str, replaced: str) -> dict:
    return {"action": action, "id": "f:case", "previous_sha256": conformance.line_sha256(replaced), "reason": reason}


def moved_files(current: str, retired: dict, *core_ledger: dict) -> Files:
    return {"_old": ([retired], {}, {"f": "defined-in: _core_x"}), "_core_x": (list(core_ledger), {"f:case": current}, {})}


def test_a_core_entry_for_a_vector_of_its_own_does_not_answer_for_the_moved_one():
    moved, own, other = (refusal_line("stem.Invalid", message=text) for text in ("moved", "own", "other"))
    retired = ledger_entry("retire", MOVE, moved)
    collision = ledger_entry("restate", "two vectors had this id", own)
    assert moved_problems(moved_files(moved, retired, collision)) == []
    assert len(moved_problems(moved_files(other, retired, collision))) == 1
    # Once the core stem restates the line that moved, that entry answers for it.
    assert moved_problems(moved_files(other, retired, collision, ledger_entry("restate", "captured again", moved))) == []


def test_a_restatement_records_no_class_reference():
    reason = 'guards changed when code moved to _core_x: they name the call; guards were [["b", null]]'
    replaced = conformance.canonical(json.loads(refusal_line("stem.Invalid")) | {"guards": [["b", None]]})
    current = {"stem.Invalid": refusal_line("stem.Invalid"), "_other.Invalid": refusal_line("_other.Invalid")}
    plain = {"_old": ([ledger_entry("restate", reason, replaced)], {"f:case": current["stem.Invalid"]}, {})}
    assert moved_problems(plain) == []
    named = ledger_entry("restate", reason + '; raises was "stem.Invalid"', replaced)
    problems = moved_problems({"_old": ([named], {"f:case": current["_other.Invalid"]}, {})})
    assert len(problems) == 1 and "only a move records one" in problems[0]
