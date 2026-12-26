"""How often the checks on claims and answers are right on text from real publications.

The pairs are correct, and ``_labelled_pairs`` plants one error into a copy of each. ``shares.json`` records
what the checks say to both. ``python -m tests.test_labelled_pairs`` writes it again after a change of a rule;
the difference shows what the change does.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import _labelled_pairs as labelled
from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
CLAIMS, ANSWERS = (load_isolated_module_uncached(f"{name}_on_labelled_pairs", SCRIPTS / f"{name}.py")
                   for name in ("_core_claims", "_core_answers"))
SHARES = labelled.FIXTURE / "shares.json"
# With no false alarm in this many cases, the rate on texts like these is below 1 % (95 % confidence).
ENOUGH = 300
# The other text that a quote is said to be missing from: another edition, a similar study, or a translation.
OTHERS = dict(labelled.TWINS) | {two: one for one, two in labelled.TWINS} | {
    "overweight.de": "overweight.en", "overweight.en": "overweight.de", "lyme.fr": "lyme.en", "lyme.en": "lyme.fr",
    "iron.es": "anaemia-criteria.es", "anaemia-criteria.es": "iron.es", "glaciers.ru": "snow-dust.ru",
    "snow-dust.ru": "glaciers.ru"}


def whole(text: str) -> str:
    return "\n\n".join(labelled.passages(text))


def source(name: str, text: str, *, complete: bool = True) -> dict[str, Any]:
    return {"id": name, "complete": complete, "texts": [text]}


def claim(text: str, quotes: Iterable[str], of: str, calculations: Any = (), absent_from: Iterable[str] = ()) -> dict[str, Any]:
    return {"text": text, "calculations": list(calculations), "evidence": [
        {"source": of, "quote": quote, "location": None, "absent_from": list(absent_from)} for quote in quotes]}


def checked(sources: list[dict[str, Any]], claims: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for start in range(0, len(claims), 20):
        block = [{"id": str(number), **given} for number, given in enumerate(claims[start:start + 20])]
        result = CLAIMS.check_claims({"schema_version": "evidence-check-claims-request/v1", "sources": sources, "claims": block})
        assert result["refusal"] is None, result["refusal"]
        yield from result["claims"]


def strongest(result: dict[str, Any]) -> str:
    """The strongest level among the findings of a claim or an answer."""
    levels = {finding["level"] for finding in result["findings"]}
    return next((level for level in ("problem", "unclear", "note") if level in levels), "nothing")


def by_text() -> Iterator[tuple[str, list[labelled.Pair]]]:
    chosen = [pair for pair in labelled.pairs() if pair.id not in labelled.TUNED]
    for text in sorted({pair.text for pair in chosen}):
        yield text, [pair for pair in chosen if pair.text == text]


def table(counts: Counter) -> dict[str, dict[str, int]]:
    found: dict[str, dict[str, int]] = {}
    for (row, column), number in sorted(counts.items()):
        found.setdefault(row, {})[column] = number
    return found


@cache
def of_claims() -> dict[str, Any]:
    applies, right, wrong = Counter(), Counter(), Counter()
    for text, mine in by_text():
        sources = [source(text, whole(text))]
        results = checked(sources, [claim(pair.claim, pair.quotes, text, labelled.with_units(pair)) for pair in mine])
        for pair, result in zip(mine, results, strict=True):
            applies["pairs"] += 1
            applies["quotes"] += len(pair.quotes)
            applies["quotes with a number at an end"] += sum(
                bool(re.match(r"\W{0,2}\d", quote) or re.search(r"\d\W{0,2}\Z", quote)) for quote in pair.quotes)
            applies["numbers"] += len(result["numbers"])
            applies["calculations"] += len(pair.calculations)
            right["pairs", strongest(result)] += 1
            right.update({(finding["level"], finding["code"]) for finding in result["findings"]})
        copies = [(error, claim(words, quotes, text, labelled.with_units(pair)))
                  for pair in mine for error, words, quotes in labelled.planted(pair)]
        for (error, _), result in zip(copies, checked(sources, [copy for _, copy in copies]), strict=True):
            wrong[error, strongest(result)] += 1
    return {"applies_to": dict(applies), "correct": table(right), "planted": table(wrong)}


def folded(text: str) -> str:
    return re.sub(r"\W+", " ", unicodedata.normalize("NFKC", text)).casefold()


@cache
def of_comparisons() -> dict[str, dict[str, int]]:
    counts = Counter()
    for text, mine in by_text():
        if text not in OTHERS:
            continue
        other, own = OTHERS[text], whole(text)
        quotes = [quote for pair in mine for quote in pair.quotes if folded(quote) not in folded(whole(other))]
        both = [source(text, own), source(other, whole(other)), source("copy", own)]
        for case, of, lacks in (("correct", text, other), ("the other source has it too", text, "copy"),
                                ("the wrong source is named", other, text)):
            for result in checked(both, [claim("They differ.", [quote], of, (), [lacks]) for quote in quotes]):
                counts[case, result["evidence"][0]["comparisons"][0]["status"]] += 1
        for quote in quotes[::4]:
            cut = [source(text, own), source("copy", own[:own.index(quote)], complete=False)]
            for result in checked(cut, [claim("They differ.", [quote], text, (), ["copy"])]):
                counts["the other source is cut off", result["evidence"][0]["comparisons"][0]["status"]] += 1
    return table(counts)


@cache
def of_citations() -> dict[str, dict[str, int]]:
    """Claims of one sentence, without a calculation, as answers that cite a numbered fact, which holds the quotes."""
    counts = Counter()
    for _, mine in by_text():
        single = [pair for pair in mine if len(CLAIMS.sentences(pair.claim)) == 1 and not pair.calculations]
        for place, pair in enumerate(single):
            other = single[(place + 1) % len(single)]
            facts = [{"id": given.id, "text": "\n".join(given.quotes)} for given in (pair, other)]
            words, stop = re.fullmatch(r"(.*?)([.。]?)", pair.claim, re.DOTALL).groups()
            named = "with numbers" if labelled.numbers(pair.claim) else "without numbers"
            for case, mark in (("correct", " [1]"), ("no citation", ""), ("cites no fact", " [7]"),
                               (f"cites another fact, {named}", " [2]")):
                result = ANSWERS.check_answer({"schema_version": "evidence-check-answer-request/v1", "facts": facts,
                                               "answer": words + mark + stop, "calculations": []})
                assert result["refusal"] is None
                codes = {finding["code"] for finding in result["findings"]}
                counts[case, "all"] += 1
                counts.update((case, code) for code in codes & {"sentence_uncited", "citation_unknown", "number_in_other_fact"})
    return table(counts)


def shares() -> dict[str, Any]:
    return {**of_claims(), "comparisons": of_comparisons(), "citations": of_citations()}


def test_the_pairs_are_well_formed():
    rows = [json.loads(line) for line in (labelled.FIXTURE / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["id"] for row in rows] == sorted({row["id"] for row in rows})
    assert {row["text"] for row in rows} == {path.stem for path in (labelled.FIXTURE / "passages").glob("*.json")}
    used = {(row["text"], number) for row in rows for number, _, _ in [*row["quotes"], *row.get("wrong", {}).get("quotes", [])]}
    assert used == {(text, number) for text in {row["text"] for row in rows} for number in range(len(labelled.passages(text)))}
    for pair in labelled.pairs():
        assert pair.claim.strip() and pair.quotes and all(quote == quote.strip() and quote for quote in pair.quotes), pair.id
        for calculation in pair.calculations:
            assert calculation["result"] in pair.claim, pair.id
            for given in calculation["inputs"].values():
                assert given["number"] in pair.quotes[given["evidence_index"]], pair.id


def test_an_error_is_planted_the_same_way_every_time_and_changes_the_pair():
    for pair in labelled.pairs():
        errors = labelled.planted(pair)
        assert errors == labelled.planted(pair)
        assert all((words, quotes) != (pair.claim, pair.quotes) for _, words, quotes in errors), pair.id


@pytest.mark.parametrize("part", ["applies_to", "correct", "planted", "comparisons", "citations"])
def test_the_checks_are_as_often_right_as_recorded(part):
    assert shares()[part] == json.loads(SHARES.read_text(encoding="utf-8"))[part]


def test_no_exact_rule_on_quotes_objects_to_a_correct_pair():
    found = of_claims()
    assert found["applies_to"]["quotes"] >= ENOUGH
    assert not {"quote_not_found", "quote_cuts_number", "quote_cuts_word", "quote_blank"} & set(found["correct"]["problem"])


def test_a_quote_cut_in_a_number_or_a_word_is_never_passed_over():
    planted = of_claims()["planted"]
    for error in ("quote cut in a number", "quote cut in a word"):
        assert set(planted[error]) <= {"problem", "unclear"}, error


def test_a_changed_number_is_never_passed_over_in_silence():
    planted = of_claims()["planted"]
    assert not planted["digits in the wrong order"].get("nothing")


def test_sources_are_told_apart():
    found = of_comparisons()
    assert set(found["correct"]) == {"absent"} and found["correct"]["absent"] >= ENOUGH
    assert set(found["the other source has it too"]) == set(found["the wrong source is named"]) == {"present"}
    assert set(found["the other source is cut off"]) == {"unknown"}


def test_a_missing_and_an_unknown_citation_are_always_found_and_never_made_up():
    found = of_citations()
    assert found["correct"]["all"] >= ENOUGH
    assert not {"sentence_uncited", "citation_unknown"} & set(found["correct"])
    assert found["no citation"]["sentence_uncited"] == found["no citation"]["all"]
    assert found["cites no fact"]["citation_unknown"] == found["cites no fact"]["all"]


if __name__ == "__main__":
    SHARES.write_text(json.dumps(shares(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
