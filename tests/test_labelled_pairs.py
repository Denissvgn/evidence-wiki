"""How often the checks on claims and answers are right on text from real publications.

The pairs are correct, and ``_labelled_pairs`` plants one error at a time into copies of them. ``shares.json``
records what the checks say to both. ``python -m tests.test_labelled_pairs`` writes it again after a change of a
rule; the difference shows what the change does.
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
# So many cases without a false alarm put its rate below 1 % (95 % confidence), but only for a rule that was never
# changed for these pairs, and only roughly, because the pairs come from few texts.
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
        block = [{**given, "id": str(number)} for number, given in enumerate(claims[start:start + 20])]
        result = CLAIMS.check_claims({"schema_version": "evidence-check-claims-request/v1", "sources": sources, "claims": block})
        assert result["refusal"] is None, result["refusal"]
        yield from result["claims"]


def strongest(findings: Iterable[dict[str, Any]]) -> str:
    """The strongest level among some findings."""
    levels = {finding["level"] for finding in findings}
    return next((level for level in ("problem", "unclear", "note") if level in levels), "nothing")


def added(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """The findings about a copy that its correct pair does not have; the others do not come from the error."""
    def named(finding: dict[str, Any]) -> tuple[str, ...]:
        place = finding["place"]
        return finding["code"], "/".join(place["path"].split("/")[3:]), str(place["text"])

    known = Counter(map(named, before["findings"]))
    found = []
    for finding in after["findings"]:
        if known[named(finding)]:
            known[named(finding)] -= 1
        else:
            found.append(finding)
    return found


def by_text() -> Iterator[tuple[str, list[labelled.Pair]]]:
    for text in sorted({pair.text for pair in labelled.pairs()}):
        yield text, [pair for pair in labelled.pairs() if pair.text == text]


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
        results = list(checked(sources, [claim(pair.claim, pair.quotes, text, pair.calculations) for pair in mine]))
        for pair, result in zip(mine, results, strict=True):
            applies["pairs"] += 1
            applies["quotes"] += len(pair.quotes)
            applies["quotes with a number at an end"] += sum(
                bool(re.match(r"\W{0,2}\d", quote) or re.search(r"\d\W{0,2}\Z", quote)) for quote in pair.quotes)
            applies["numbers"] += len(result["numbers"])
            applies["calculations"] += len(pair.calculations)
            right["pairs", strongest(result["findings"])] += 1
            right.update({(finding["level"], finding["code"]) for finding in result["findings"]})
        copies = [(error, before, claim(words, quotes, text, pair.calculations))
                  for pair, before in zip(mine, results, strict=True) for error, words, quotes in labelled.planted(pair)]
        for (error, before, _), after in zip(copies, checked(sources, [copy for *_, copy in copies]), strict=True):
            wrong[error, strongest(added(before, after))] += 1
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
    """The claims without a calculation as answers of one sentence that cite a numbered fact, which holds the quotes."""
    counts = Counter()
    for _, mine in by_text():
        plain = [pair for pair in mine if not pair.calculations]
        for place, pair in enumerate(plain):
            other = plain[(place + 1) % len(plain)]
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
    assert set(labelled.CHANGED_FOR) < {row["id"] for row in rows}
    for pair in labelled.pairs():
        assert pair.claim.strip() and pair.quotes and all(quote == quote.strip() and quote for quote in pair.quotes), pair.id
        # One sentence each; the one point in front of a capital letter is that of a German date.
        assert not re.search(r"[.!?。]\s*(?=[^\W\d_])(?![a-zà-ÿа-я])(?!Dezember)", pair.claim[:-1]), pair.id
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


def test_no_correct_pair_is_called_a_problem():
    found = of_claims()
    assert "problem" not in found["correct"]
    # The rules on quotes were never changed for these pairs.
    assert found["applies_to"]["quotes"] >= ENOUGH
    assert not any(code.startswith("quote_") for code in labelled.CHANGED_FOR.values())


def test_a_calculation_without_percent_signs_and_scale_words_is_judged_the_same():
    with_calculations = [pair for pair in labelled.pairs() if pair.calculations]
    assert sum(labelled.with_units(pair) != list(pair.calculations) for pair in with_calculations) > 30
    for pair in with_calculations:
        sources = [source("s", whole(pair.text))]
        both = [claim(pair.claim, pair.quotes, "s", given) for given in (labelled.with_units(pair), pair.calculations)]
        first, second = checked(sources, both)
        assert first["numbers"] == second["numbers"], pair.id
        assert [item["code"] for item in first["findings"]] == [item["code"] for item in second["findings"]], pair.id


def test_a_quote_cut_in_a_number_or_a_word_is_never_passed_over():
    planted = of_claims()["planted"]
    for error in ("quote cut in a number", "quote cut in a word"):
        assert set(planted[error]) <= {"problem", "unclear"}, error


def test_a_changed_number_is_never_passed_over_in_silence():
    planted = of_claims()["planted"]
    for error in ("digit changed", "digits in the wrong order"):
        assert not planted[error].get("nothing"), error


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
