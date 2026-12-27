"""Whole runs of a host with the answers of a real model: from the question to a summary that passed every check.

The answers were recorded once (see ``_recorded_host``), so nothing here needs a model. The runs go through the command
of the built package, as a host in another program would use it. Errors are then planted into what came out.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from tests import _labelled_pairs as labelled
from tests import _recorded_host as recorded
from tests import test_core_command as commands
from tests.test_labelled_pairs import added, checked

artifacts, installed = commands.artifacts, commands.installed
RUNS = sorted(path.stem for path in recorded.RUNS.glob("*.json"))
LANGUAGES = {"English": "en", "German": "de"}


def through_the_command(installed: Path, seed: str, said: list[bytes]) -> recorded.Call:
    """The operations of the installed package, each in a process of its own. ``said`` collects what they print."""
    def call(operation: str, request: dict[str, Any]) -> dict[str, Any]:
        completed = commands.command(installed, commands.encoded(operation, request), seed=seed)
        code, result = commands.answered(completed)
        assert code == 0
        said.append(completed.stdout)
        return result

    return call


@pytest.fixture(scope="module")
def ended(installed) -> dict[str, tuple[recorded.Host, dict[str, Any], list[bytes]]]:
    found = {}
    for name in RUNS:
        said: list[bytes] = []
        host = recorded.Host(recorded.load(name), through_the_command(installed, "1", said))
        found[name] = host, host.run(), said
    return found


def outcomes(host: recorded.Host, operation: str) -> list[str]:
    return [result["outcome"] for name, _, result in host.calls if name == operation]


@pytest.mark.parametrize("name", RUNS)
def test_a_run_ends_by_itself_with_checked_claims_and_a_checked_answer(ended, name):
    host, end, _ = ended[name]
    assert end["claims"] and end["answer"] and not host.dropped
    assert outcomes(host, "check_claims")[-1] in ("note", "no_findings")
    assert end["outcome"] in ("note", "no_findings")
    with pytest.raises(StopIteration):
        next(host._answers)  # the model was asked as often as it answered


def test_the_runs_hold_a_repair_a_comparison_and_calculations(ended):
    """What the recorded answers happen to show; without one of these, the runs would test less than they say."""
    # The one corrected its quote, the other took back a calculation that nothing needed.
    for name, first, claim, removed in (("drivers", "problem", "petrol-rise", 0), ("prices", "unclear", "cpi-annual-rate", 1)):
        host, _, _ = ended[name]
        assert outcomes(host, "check_claims") == [first, "note"]
        compared = next(result for operation, _, result in host.calls if operation == "compare_rounds")
        assert [item["id"] for item in compared["claims"] if item["state"] == "changed"] == [claim]
        assert compared["removed_findings"] == removed
    claims = [claim for _, end, _ in ended.values() for claim in end["claims"]]
    assert sum(bool(item["absent_from"]) for claim in claims for item in claim["evidence"]) >= 5
    assert sum(len(claim["calculations"]) for claim in claims) >= 2
    assert any(end["calculations"] for _, end, _ in ended.values())


@pytest.mark.parametrize("name", RUNS)
def test_a_run_gives_the_same_bytes_again(ended, installed, name):
    said: list[bytes] = []
    host = recorded.Host(recorded.load(name), through_the_command(installed, "2", said))
    assert host.run() == ended[name][1]
    assert said == ended[name][2]


@pytest.mark.parametrize("name", RUNS)
def test_a_reviewer_gets_the_result_of_the_writer_from_the_same_input(ended, name):
    host, end, _ = ended[name]
    for operation, given in (
        ("check_claims", {"sources": recorded.sources_of(recorded.load(name)), "claims": end["claims"]}),
        ("check_answer", {"facts": end["facts"], "answer": end["answer"], "calculations": end["calculations"]}),
    ):
        reviewed = recorded.in_this_process(operation, recorded.request(operation, **given))
        assert reviewed == next(result for name, _, result in reversed(host.calls) if name == operation)


def test_a_model_that_never_corrects_itself_ends_the_run_without_the_claim():
    run = recorded.load("drivers")
    first, *_, answer = run["answers"]
    answer = {**answer, "answer": "Transport drove the change [3]."}
    host = recorded.Host({**run, "answers": [first] * (recorded.REPAIRS + 1) + [answer]})
    end = host.run()
    assert outcomes(host, "check_claims") == ["problem"] * (recorded.REPAIRS + 1)
    assert host.dropped == ["petrol-rise"] and "petrol-rise" not in [fact["id"] for fact in end["facts"]]


# ----------------------------------------------------------------------- planted errors


def with_errors(claim: dict[str, Any], language: str, sources: list[str]) -> list[tuple[str, dict[str, Any]]]:
    """Copies of a claim with one error each that a rule of the library covers."""
    quotes = tuple(item["quote"] for item in claim["evidence"])
    pair = labelled.Pair(claim["id"], "", language, "", claim["text"], quotes, tuple(claim["calculations"]), None)
    copies = [
        (error, {**claim, "text": text, "evidence": [{**item, "quote": quote} for item, quote in zip(claim["evidence"], changed, strict=True)]})
        for error, text, changed in labelled.planted(pair)
    ]

    def with_evidence(error: str, **fields: Any) -> None:
        copies.append((error, {**claim, "evidence": [{**claim["evidence"][0], **fields}, *claim["evidence"][1:]]}))

    first = claim["evidence"][0]
    words = first["quote"].split()
    with_evidence("a word of the quote changed", quote=" ".join([*words[:2], "hardly", *words[3:]]))
    with_evidence("said to be missing where it stands", absent_from=[first["source"]])
    for other in sources:
        if other != first["source"]:
            with_evidence("another source named", source=other)
    for index, given in enumerate(claim["calculations"]):
        assert given["expression"].count("-") == 1
        turned = {**given, "expression": given["expression"].replace("-", "+")}
        copies.append(("a sum for a difference", {**claim, "calculations": [*claim["calculations"][:index], turned, *claim["calculations"][index + 1:]]}))
    return copies


@pytest.mark.parametrize("name", RUNS)
def test_every_planted_error_in_a_claim_is_found(ended, name):
    run, end = recorded.load(name), ended[name][1]
    sources, language = recorded.sources_of(run), LANGUAGES[run["language"]]
    copies = [(error, index, copy) for index, claim in enumerate(end["claims"])
              for error, copy in with_errors(claim, language, [source["id"] for source in sources])]
    right, wrong = list(checked(sources, end["claims"])), checked(sources, [copy for *_, copy in copies])
    missed = [(error, copy["text"]) for (error, index, copy), result in zip(copies, wrong, strict=True) if not added(right[index], result)]
    # A month without its year is not read as a date, so another one in its place is not noticed.
    assert len(copies) >= 5 * len(end["claims"]) and {error for error, _ in missed} <= {"another month"}, missed
    known = set(re.findall(r"[A-Z][a-z]+", " ".join(claim["text"] for claim in end["claims"])))
    for _, text in missed:
        month = next(word for word in re.findall(r"[A-Z][a-z]+", text) if word not in known)
        assert f"{month} 20" not in text, text


@pytest.mark.parametrize("name", RUNS)
def test_a_quote_is_found_at_its_place_and_nowhere_else(ended, name):
    """The recorded model names no locations, so the places at which the first round found its quotes stand in for them."""
    sources, claims = recorded.sources_of(recorded.load(name)), ended[name][1]["claims"]
    right = list(checked(sources, claims))
    for claim, before in zip(claims, right, strict=True):
        held, wanted = claim["evidence"][0], before["evidence"][0]["position"]
        texts = next(source["texts"] for source in sources if source["id"] == held["source"])
        elsewhere = next(index for index, text in enumerate(texts) if held["quote"] not in text)
        for place, expected in (
            ({key: wanted[key] for key in ("text_index", "start", "end")}, set()),
            ({"text_index": wanted["text_index"], "start": 0, "end": len(texts[wanted["text_index"]])}, set()),
            ({"text_index": wanted["text_index"], "start": wanted["start"], "end": wanted["end"] - 12}, {"quote_not_at_location"}),
            ({"text_index": elsewhere, "start": 0, "end": len(texts[elsewhere])}, {"quote_not_at_location"}),
        ):
            moved = {**claim, "evidence": [{**held, "location": place}, *claim["evidence"][1:]]}
            found = {finding["code"] for finding in added(before, next(checked(sources, [moved])))}
            assert {code for code in found if code.startswith("quote")} == expected, (claim["id"], place)


@pytest.mark.parametrize("name", RUNS)
def test_every_planted_error_in_the_answer_is_found(ended, name):
    end = ended[name][1]
    answer = end["answer"]

    def found(text: str) -> list[str]:
        result = recorded.in_this_process("check_answer", recorded.request("check_answer", facts=end["facts"], answer=text, calculations=end["calculations"]))
        return [finding["code"] for finding in result["findings"] if finding["level"] != "note"]

    citations = list(re.finditer(r" ?\[[\d, ]+\]", answer))
    assert not found(answer) and len(citations) == recorded.load(name)["sentences"]
    for citation in citations:
        before, after = answer[: citation.start()], answer[citation.end():]
        assert "sentence_uncited" in found(before + after)
        assert "citation_unknown" in found(f"{before} [{len(end['facts']) + 1}]{after}")
    # Another fact cited, where the sentence has a number that this fact lacks.
    numbers = [set(re.findall(r"\d+[.,]\d", fact["text"])) for fact in end["facts"]]
    moved = 0
    for citation in citations:
        first = answer.rfind("]", 0, citation.start()) + 1
        for number in set(re.findall(r"\d+[.,]\d", answer[first : citation.start()])):
            other = next((place for place, held in enumerate(numbers, 1) if number not in held), None)
            if other is not None and any(number in held for held in numbers):
                codes = found(f"{answer[: citation.start()]} [{other}]{answer[citation.end():]}")
                assert {"number_in_other_fact", "number_unclear"} & set(codes), number
                moved += "number_in_other_fact" in codes
    # A last digit changed so that no fact has the number.
    held = json.dumps(end["facts"], ensure_ascii=False)
    places = list(re.finditer(r"\d+[.,]\d", answer))
    changed = 0
    for number in places:
        other = next(new for digit in "5678901234" if (new := number[0][:-1] + digit) not in held and new != number[0])
        changed += 1
        assert set(found(answer[: number.start()] + other + answer[number.end() :])) & {"number_not_found", "number_looks_computed", "number_unclear", "calculation_unused"}, other
    assert moved >= 3 and changed == len(places) >= 6
