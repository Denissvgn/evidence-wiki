"""How many conflicts the picking of pairs finds and how much else, and what a model says about picked pairs.

``tests/fixtures/contradictions`` holds, in ``pairs.jsonl``, four pairs of claims about which the sources disagree
and forty pairs picked from the correct statements of the labelled pairs, spread over the ranks, each with the labels
that a reader accepts. ``electric-cars.jsonl`` and ``marathon.jsonl`` are sets of their own: claims on questions, made
up to read like those of a workspace, each from a source that says it in that sentence, some of them in conflict with
another. Both were used to choose the rules, so they do not say how the rules do on claims that nobody saw. The
marathon set was measured once before that, at the commit that first took the electric cars, and that measurement is
kept here: it is the only one of a set that no rule was chosen on.

``answers.jsonl`` holds recorded answers of models to the requests of ``pairs.jsonl``, one JSON object per line with
``pair``, ``model`` and ``answer``. Those of ``claude-haiku-5-5`` were given to the requests as commit 7e244e5 wrote
them, which gave each source a title and a year of publication, and no effective date; they are checked with those
dates, the ones that ``labelled-pairs/SOURCES.md`` gives. The scores of the answers count the pairs about which the
reader expects a conflict apart from the others, and say what became of each of the former. ``scores.json`` records what
all of this gives. ``python -m tests.test_contradiction_scores`` writes it again after a change of a rule or with new
answers; the difference shows what changed.

The planted errors are those of the labelled pairs: each correct statement and its copy with another number are a
conflict by construction. The statements are split by their texts into two halves, and each half is one workspace
with all its statements and all their copies. The thresholds were first chosen on the first half.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

from tests import _labelled_pairs as labelled
from tests._script_loader import load_script

RULES = load_script("contradiction_scores_command", "find_contradictions.py")._contradictions
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "contradictions"
SCORES = FIXTURE / "scores.json"
# The marathon set before any rule was changed for it.
BEFORE_TUNING = {
    "claims": 52,
    "conflicts": 10,
    "picked": 30,
    "rank of each conflict": {
        "F1": 7, "F2": None, "F3": 10, "F4": 23, "F5": 1, "F6": None, "F7": None, "F8": None, "F9": None, "F10": 12},
    "rank among the pairs of its question": {
        "F1": 1, "F2": None, "F3": 2, "F4": 1, "F5": 1, "F6": None, "F7": None, "F8": None, "F9": None, "F10": 2},
}
FIRST_HALF = {"anaemia-criteria.es", "iron.es", "climate-2023.en", "climate-2024.en", "glaciers.ru", "insects-2017.en",
              "insects-2024.en", "long-contexts.en"}


def claim(text: str, source: str, quotes: tuple[str, ...], question: str | None = None) -> dict[str, Any]:
    return {"id": text, "kind": "grounded", "text": text, "question": question, "sources": [source],
            "quotes": [{"source": source, "quote": quote} for quote in quotes], "key": None}


def statements(half: str) -> list[labelled.Pair]:
    return [pair for pair in labelled.pairs() if half == "all" or (pair.text in FIRST_HALF) == (half == "first")]


def lines(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (FIXTURE / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def rows() -> list[dict[str, Any]]:
    return lines("pairs.jsonl")


def built(reference: dict[str, Any], question: str | None = None) -> dict[str, Any]:
    """A claim of ``pairs.jsonl``: a statement of the labelled pairs, or a claim of its own with places of quotes."""
    if "statement" in reference:
        pair = next(pair for pair in labelled.pairs() if pair.id == reference["statement"])
        return claim(pair.claim, pair.text, pair.quotes, question)
    passages = labelled.passages(reference["text"])
    quotes = tuple(passages[number][start:end] for number, start, end in reference["quotes"])
    return claim(reference["claim"], reference["text"], quotes, question)


def counted(found: list[dict[str, Any]]) -> dict[str, int]:
    return {"picked": len(found), "same_question": sum(RULES.SAME_QUESTION in pair["reasons"] for pair in found)}


@cache
def correct(half: str) -> list[dict[str, Any]]:
    return RULES.likely_pairs([claim(pair.claim, pair.text, pair.quotes) for pair in statements(half)])["pairs"]


def planted(half: str) -> dict[str, list[int]]:
    """Of each kind of error, how many copies are picked with their statement, among all statements and copies."""
    claims, wanted = [], []
    for pair in statements(half):
        right = claim(pair.claim, pair.text, pair.quotes)
        claims.append(right)
        for error, text, _quotes in labelled.planted(pair):
            if text != pair.claim:  # an error in a quote alone leaves no second claim
                wrong = claim(text, pair.text, pair.quotes)
                claims.append(wrong)
                wanted.append((error, RULES.pair_id(right, wrong)))
    found = {pair["id"] for pair in RULES.likely_pairs(claims)["pairs"]}
    counts: dict[str, list[int]] = {}
    for error, identity in wanted:
        count = counts.setdefault(error, [0, 0])
        count[0] += identity in found
        count[1] += 1
    return dict(sorted(counts.items()))


def known() -> dict[str, Any]:
    """The rank of each known conflict in a workspace of all statements, with its two claims on one question."""
    workspace = {pair.claim: claim(pair.claim, pair.text, pair.quotes) for pair in labelled.pairs()}
    wanted = {}
    for row in rows():
        if row["name"].startswith("q"):
            both = [built(reference, row["name"]) for reference in row["claims"]]
            workspace.update({one["text"]: one for one in both})
            wanted[row["name"]] = RULES.pair_id(*both)
    found = RULES.likely_pairs(list(workspace.values()))["pairs"]
    ranks = {pair["id"]: (rank, pair["reasons"]) for rank, pair in enumerate(found, start=1)}
    return {
        **counted(found),
        "rank and reasons": {name: list(ranks.get(identity, (None, []))) for name, identity in wanted.items()},
    }


def question_set(name: str) -> dict[str, Any]:
    """What is found of the conflicts of a set of claims on questions, at which rank of all and of one question."""
    given = lines(f"{name}.jsonl")
    claims = [claim(row["claim"], row["source"], (row["claim"],), row["question"]) for row in given]
    conflicts: dict[str, list[dict[str, Any]]] = {}
    for row, one in zip(given, claims, strict=True):
        if row["conflict"]:
            conflicts.setdefault(row["conflict"], []).append(one)
    found = RULES.likely_pairs(claims)["pairs"]
    ranks = {pair["id"]: rank for rank, pair in enumerate(found, start=1)}
    within = {}
    for conflict, both in sorted(conflicts.items()):
        identity, places = RULES.pair_id(*both), []
        for question in {one["question"] for one in both}:
            of_question = [pair["id"] for pair in RULES.likely_pairs(claims, question)["pairs"]]
            places += [of_question.index(identity) + 1] if identity in of_question else []
        within[conflict] = min(places, default=None)
    return {
        "claims": len(claims),
        "conflicts": len(conflicts),
        **counted(found),
        "rank of each conflict": {
            conflict: ranks.get(RULES.pair_id(*both)) for conflict, both in sorted(conflicts.items())},
        "rank among the pairs of its question": within,
    }


def picking() -> dict[str, Any]:
    of_all = {half: len(statements(half)) for half in ("first", "second", "all")}
    sample = [row for row in rows() if row["name"].startswith("s")]
    picked = {pair["id"] for pair in correct("all")}
    return {
        "known conflicts": known(),
        "electric cars": question_set("electric-cars"),
        "marathon": {"before the rules were changed for it": BEFORE_TUNING, "now": question_set("marathon")},
        "planted errors picked, of": {half: planted(half) for half in ("first", "second")},
        "correct statements": {
            half: {**counted(correct(half)), "of pairs": number * (number - 1) // 2} for half, number in of_all.items()
        },
        "sample of them": {
            "pairs": len(sample),
            "still picked": sum(row["pair"] in picked for row in sample),
            "a reader calls a conflict": sum(row["expected"][0] in RULES.CONFLICTING for row in sample),
        },
    }


@cache
def published() -> dict[str, dict[str, Any]]:
    """The title and year of each work of the labelled pairs, as the list of sources gives them."""
    found = {}
    for part in (labelled.FIXTURE / "SOURCES.md").read_text(encoding="utf-8").split("\n## ")[1:]:
        year = re.search(r"- Published in: .*?(\d{4})\s*$", part, re.MULTILINE)
        found[re.match(r"`labelled-pairs-([^`]+)`", part)[1]] = {
            "title": re.search(r"- Title: (.+)", part)[1], "date": year[1] if year else None}
    return found


def dated(one: dict[str, Any]) -> dict[str, Any]:
    """A claim with what its request said of its source. A work in two languages has one entry."""
    source = one["sources"][0]
    work = published().get(source) or published()[source.rsplit(".", 1)[0]]
    return {**one, "about": [{"source": source, **work}]}


def answered() -> list[dict[str, Any]]:
    return lines("answers.jsonl")


def answer_scores() -> dict[str, Any]:
    """Of each model, how many labels are right, wrong and refused, with and without an expected conflict."""
    by_id = {row["pair"]: row for row in rows()}
    scores: dict[str, dict[str, Any]] = {}
    for given in answered():
        row = by_id[given["pair"]]
        claims = [dated(built(reference)) for reference in row["claims"]]
        sources = {one["sources"][0]: ["\n\n".join(labelled.passages(one["sources"][0]))] for one in claims}
        result = RULES.check_label({"id": row["pair"], "claims": claims}, given["answer"], sources)
        model = scores.setdefault(given["model"], {
            "with a conflict": {"right": 0, "wrong": 0, "refused": 0},
            "without a conflict": {"right": 0, "wrong": 0, "refused": 0},
            "expected conflicts": {},
            "reasons of refusals": Counter(),
        })
        conflict = row["expected"][0] in RULES.CONFLICTING
        codes = sorted({reason["code"] for reason in result["reasons"]})
        if result["status"] == "proposed":
            outcome = "right" if result["label"] in row["expected"] else "wrong"
        else:
            outcome = "refused"
            model["reasons of refusals"].update(codes)
        model["with a conflict" if conflict else "without a conflict"][outcome] += 1
        if conflict:
            said = result["label"] or "nothing"
            became = f"{said}, {outcome}" + (f": {', '.join(codes)}" if codes else "")
            model["expected conflicts"][row["name"]] = became
    return {
        name: {**model, "reasons of refusals": dict(sorted(model["reasons of refusals"].items()))}
        for name, model in sorted(scores.items())
    }


def scores() -> dict[str, Any]:
    return {"picking": picking(), "answers": answer_scores()}


def test_the_picking_gives_the_recorded_scores():
    recorded = json.loads(SCORES.read_text(encoding="utf-8"))["picking"]

    assert picking() == recorded
    assert all(rank for rank, _reasons in recorded["known conflicts"]["rank and reasons"].values())
    assert len(recorded["known conflicts"]["rank and reasons"]) == 4
    assert (recorded["electric cars"]["conflicts"], recorded["marathon"]["now"]["conflicts"]) == (9, 10)


def test_every_pair_of_the_fixture_keeps_its_id():
    found = rows()

    assert len(found) == 44
    assert [row["pair"] for row in found] == [RULES.pair_id(*map(built, row["claims"])) for row in found]
    assert all(set(row["expected"]) <= set(RULES.LABELS) for row in found)
    # An update of a figure is a conflict between the two claims as well.
    assert [row["expected"] for row in found[:2]] == [["updated", "contradiction"]] * 2


def test_recorded_answers_give_the_recorded_scores():
    assert len(answered()) >= len(rows())
    assert {given["pair"] for given in answered()} <= {row["pair"] for row in rows()}
    assert answer_scores() == json.loads(SCORES.read_text(encoding="utf-8"))["answers"]


if __name__ == "__main__":
    SCORES.write_text(json.dumps(scores(), indent=1) + "\n", encoding="utf-8")
