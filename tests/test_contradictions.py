"""Pairs of claims that may contradict each other, the question about them, and the check of an answer."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
import yaml

from tests._script_loader import load_script

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
FIND = load_script("contradictions_command", "find_contradictions.py")
RULES = FIND._contradictions
LINT = load_script("contradictions_lint", "lint.py")


def claim(text: str, source: str = "web:a", *, question: str | None = None, quote: str | None = None,
          key: tuple | None = None) -> dict[str, Any]:
    return {
        "id": text, "kind": "grounded", "text": text, "question": question, "sources": [source],
        "quotes": [{"source": source, "quote": quote or text}], "key": key,
    }


def picked(*claims: dict[str, Any]) -> list[tuple[list[str], str, str]]:
    return [
        (pair["reasons"], pair["claims"][0]["text"], pair["claims"][1]["text"])
        for pair in RULES.likely_pairs(list(claims))["pairs"]
    ]


def reasons(one: str, other: str, *, question: str | None = None, sources: tuple[str, str] = ("web:a", "web:b")):
    found = picked(claim(one, sources[0], question=question), claim(other, sources[1], question=question))
    return found[0][0] if found else []


@pytest.mark.parametrize(("one", "other", "expected"), [
    ("Shipping SO2 emissions were 3.0 Tg in 2020.", "Shipping emitted 2.0 Tg of SO2 in 2020.", ["other_value"]),
    ("The sieve had a mesh of 0.8 mm.", "The sieve had a mesh under 0.5 mm.", ["other_value"]),
    ("The plant cost $5 million to build.", "The plant cost $7 million to build.", ["other_value"]),
    ("Obesity among adults rose by 3 percentage points.", "Obesity among adults rose by 5 percentage points.",
     ["other_value"]),
    ("Insect biomass was related to temperature.", "Insect biomass was not related to temperature.",
     ["other_direction"]),
    ("The glacier area increased in the valley.", "The glacier area decreased in the valley.", ["other_direction"]),
    ("Sales of the firm rose 3 percent.", "Sales of the firm fell 3 percent.", ["other_direction"]),
    ("The loss of the firm was -3 percent.", "The loss of the firm was 3 percent.", ["other_value"]),
    ("The law on water was passed in 2019.", "The law on water was passed in 2018.", ["other_value"]),
    ("Sales were 41 million and profit 5 million.", "Sales were 41 million and profit 9 million.", ["other_value"]),
    ("GDP grew 2%.", "GDP grew 3%.", ["other_value"]),
])
def test_a_pair_is_picked_for_its_reason(one, other, expected):
    assert reasons(one, other) == expected


def test_claims_on_one_question_from_two_sources_are_picked_without_another_reason():
    one, other = "Warm summers help insects in reserves.", "Insects in reserves depend on land use."

    assert reasons(one, other, question="q1") == ["same_question"]
    assert reasons(one, other, question="q1", sources=("web:a", "web:a")) == []
    assert reasons(one, other) == []


def test_claims_in_two_languages_are_found_by_names_units_and_a_question():
    german = "Die SO2-Emissionen der Schifffahrt betrugen 2020 noch 3,0 Tg."
    english = "Shipping SO2 emissions were 2.0 Tg in 2020."

    assert reasons(german, english, question="q1") == ["other_value"]
    assert reasons("Die Biomasse der Insekten in Krefeld sank.", "Insects of Krefeld were counted.",
                   question="q1") == ["same_question"]


@pytest.mark.parametrize(("one", "other"), [
    # the same value in another scale or notation
    ("Output was 3.0 million tonnes.", "Output was 3 million tonnes."),
    ("Output was 3.0 million tonnes.", "Output was 3 Mt."),
    ("Output was 3.0 million tonnes.", "Output was 3,000,000 tonnes."),
    ("The town had 1,234 houses then.", "The town had 1.234 houses then."),
    # a rounded value
    ("Emissions of the port were 37.8 Gt.", "Emissions of the port were 38 Gt."),
    ("The city has about 2,000 schools.", "The city has 1,987 schools."),
    # two parts of one table
    ("Food prices rose by 3.2% over the year.", "Energy prices rose by 9.0% over the year."),
    # a claim that states only some of the values of another
    ("Emissions fell from 10.4 Tg to 3.0 Tg.", "Emissions fell from 10.4 Tg."),
    # claims about different things
    ("The mean age of patients was 47 years.", "The reservoir holds 12 km³ of water."),
])
def test_what_does_not_conflict_is_not_picked(one, other):
    assert reasons(one, other, sources=("web:a", "web:a")) == []


def test_two_claims_with_one_text_and_two_structured_claims_with_one_key_are_no_pair():
    same = "Output was 3 Mt in the north."
    assert picked(claim(same, "web:a"), claim(same.replace(" was ", "  was "), "web:b")) == []

    key = ("output", "was", "mt", "north")
    one, other = "Output was 3 Mt north.", "Output was 4 Mt north."
    assert picked(claim(one, key=key), claim(other, key=key)) == []
    assert picked(claim(one), claim(other)) != []


def test_claims_about_other_years_come_last():
    found = picked(
        claim("Shipping emitted 3 Tg of SO2 in 2020.", "web:a"),
        claim("Shipping emitted 9 Tg of SO2 in 2012.", "web:b"),
        claim("Shipping emitted 2 Tg of SO2 in 2020.", "web:c"),
    )

    assert [(one, other) for _, one, other in found][0] == (
        "Shipping emitted 3 Tg of SO2 in 2020.", "Shipping emitted 2 Tg of SO2 in 2020.")
    assert all("2012" in one + other for _, one, other in found[1:])
    assert len(found) == 3


def test_the_same_claims_give_the_same_pairs_and_an_id_that_other_claims_do_not_change():
    claims = [claim(f"Plant {name} made {number} Mt of steel.", f"web:{name}")
              for number, name in enumerate(["north", "north", "south", "east"], start=1)]

    first, second = RULES.likely_pairs(claims), RULES.likely_pairs(claims)
    assert json.dumps(first) == json.dumps(second)
    wider = RULES.likely_pairs([claim("Water is wet.", "web:z"), *claims])
    assert {pair["id"] for pair in first["pairs"]} == {pair["id"] for pair in wider["pairs"]}


def losses(count: int, **extra: Any) -> list[dict[str, Any]]:
    """Claims on one subject, all in the same words, each with its own value."""
    return [claim(f"Batteries of electric cars lose {number + 1}% of capacity.", f"web:{number}", **extra)
            for number in range(count)]


def test_claims_on_one_subject_are_still_compared_when_there_are_many():
    assert len(RULES.likely_pairs(losses(20))["pairs"]) == 190
    assert len(RULES.likely_pairs(losses(21))["pairs"]) == 210


def test_two_claims_on_one_question_are_compared_in_a_workspace_of_any_size():
    # Over the size up to which every two claims are compared, and every word in too many claims to lead anywhere.
    claims = losses(700)
    claims[0] = {**claims[0], "question": "q"}
    claims[699] = {**claims[699], "question": "q"}

    [found] = RULES.likely_pairs(claims)["pairs"]

    assert [one["sources"] for one in found["claims"]] == [["web:0"], ["web:699"]]


@pytest.mark.parametrize(("one", "other"), [
    ("The canal is 12 km long.", "The canal is 15 kilometres long."),
    ("Der Kanal ist 12 Kilometer lang.", "Der Kanal ist 15 km lang."),
    ("The bridge weighs 40 tonnes.", "The bridge weighs 55 t."),
    ("The bridge weighs 40 metric tons.", "The bridge weighs 55 tonnes."),
    ("The reactor cost 2 billion euros.", "The reactor cost €3 billion."),
    ("The reactor cost $2 billion.", "The reactor cost 3 billion dollars."),
    ("The reactor cost 2 bn euros.", "The reactor cost 3 billion EUR."),
    ("The hall covers 500 square metres.", "The hall covers 700 m²."),
    ("The oven reached 200 °C.", "The oven reached 300 degrees Celsius."),
    ("The plant used 5 kilowatt-hours.", "The plant used 9 kWh."),
    ("Surveys of the lake took 3 hours.", "Surveys of the lake took 5 h."),
])
def test_one_unit_in_two_spellings_is_one_unit(one, other):
    assert reasons(one, other) == ["other_value"]


@pytest.mark.parametrize(("one", "other"), [
    ("The canal is 3000 m long.", "The canal is 3 km long."),  # spellings only, nothing is converted
    ("Patients took the drug for 6 weeks.", "Patients took the drug for 3 months."),
])
def test_two_units_are_not_compared(one, other):
    assert reasons(one, other) == []


@pytest.mark.parametrize(("one", "other"), [
    ("Die Methode zeigt eine Wirkung.", "Die Methode zeigt keine Wirkung."),
    ("Die Methode ist wirksam.", "Die Methode ist nicht wirksam."),
    ("Le traitement est efficace.", "Le traitement n'est pas efficace."),
    ("Le traitement guérit la maladie.", "Le traitement ne guérit pas la maladie."),
    ("El método tiene efecto en adultos.", "El método nunca tiene efecto en adultos."),
    ("El método funciona con pacientes.", "El método funciona sin pacientes."),
])
def test_a_denial_is_read_in_more_languages(one, other):
    assert reasons(one, other) == ["other_direction"]


def test_claims_on_one_question_need_to_share_only_a_little():
    assert reasons(
        "Frequent fast charging clearly speeds up the ageing of the battery.",
        "Cars charged mostly at fast chargers lost no more range than cars charged at home.",
        question="q1",
    ) == ["same_question"]


@pytest.mark.parametrize(("one", "other", "reason"), [
    ("Dehydration reached 3%.", "A usual loss is 5%.", "other_value"),
    ("Stretching keeps legs fresh.", "Soreness was not lower afterwards.", "other_direction"),
])
def test_two_answers_to_one_question_can_differ_without_a_shared_word(one, other, reason):
    assert reasons(one, other, question="q1") == [reason, "same_question"]
    assert reasons(one, other) == []
    assert reasons(one, other, question="q1", sources=("web:a", "web:a")) == []

    # They come behind the pairs that share a word.
    found = picked(
        claim(one, "web:a", question="q1"), claim(other, "web:b", question="q1"),
        claim("Warm summers help insects.", "web:c", question="q2"),
        claim("Insects depend on land use.", "web:d", question="q2"),
    )
    assert [pair_reasons for pair_reasons, _one, _other in found] == [["same_question"], [reason, "same_question"]]


def test_the_power_of_a_unit_is_no_value():
    values, _years = RULES._values("The forcing of the gases was 3 W m−2.")

    assert [(unit, [number.value for number in of_unit]) for unit, of_unit in values.items()] == [("w", [3])]


def test_claims_over_the_limit_are_counted_and_not_compared():
    claims = [claim(f"Item{number} weighs {number} kg.", "web:a") for number in range(RULES.MOST_CLAIMS)]
    claims += [claim("Item0 weighs 7 kg.", "web:b"), claim("Item0 weighs 8 kg.", "web:c")]

    found = RULES.likely_pairs(claims)

    assert found["claims_left_out"] == 2
    assert not any("web:b" in one["sources"] for pair in found["pairs"] for one in pair["claims"])


# --------------------------------------------------------------------------- the check of an answer


FIRST = "In the north, the plant made 3.0 Mt of steel in 2020. No output was recorded in the south."
SECOND = "In the north, the plant made 2.0 Mt of steel in 2020. The mill did not close."
TEXTS = {"web:a": [FIRST], "web:b": [SECOND]}


def pair() -> dict[str, Any]:
    claims = [
        claim("The north plant made 3.0 Mt of steel in 2020.", "web:a",
              quote="the plant made 3.0 Mt of steel in 2020."),
        claim("The north plant made 2.0 Mt of steel in 2020.", "web:b",
              quote="the plant made 2.0 Mt of steel in 2020."),
    ]
    found = RULES.likely_pairs(claims)["pairs"]
    assert len(found) == 1
    return found[0]


def answer(label: str = "contradiction", **changes: Any) -> dict[str, Any]:
    given = {
        "label": label,
        "a_quote": "the plant made 3.0 Mt of steel in 2020.",
        "b_quote": "the plant made 2.0 Mt of steel in 2020.",
        "differs": "the year" if label == "other_scope" else None,
        "common": {"subject": "north plant", "predicate": "made steel", "unit": "Mt", "scope": "2020"}
        if label in RULES.CONFLICTING else None,
    }
    return {**given, **changes}


def codes(result: dict[str, Any]) -> list[str]:
    return [reason["code"] for reason in result["reasons"]]


def test_the_request_has_both_claims_their_quotes_and_the_shape_of_the_answer():
    asked = RULES.label_request(pair())

    assert asked["schema_version"] == "evidence-label-contradiction-request/v1"
    assert [asked[side]["quotes"][0]["source"] for side in "ab"] == ["web:a", "web:b"]
    assert asked["answer_schema"]["properties"]["label"]["enum"] == list(RULES.LABELS)
    assert all(label in asked["answer_schema"]["properties"]["label"]["description"] for label in RULES.LABELS)
    assert asked["answer_schema"]["additionalProperties"] is False


@pytest.mark.parametrize("label", list(RULES.LABELS))
def test_each_label_is_proposed_with_quotes_that_stand_in_their_sources(label):
    result = RULES.check_label(pair(), answer(label), TEXTS)

    assert (result["status"], result["label"], codes(result)) == ("proposed", label, [])
    assert [quote["source"] for quote in result["quotes"]] == ["web:a", "web:b"]
    assert (result["page"] is not None) == (label == "contradiction")


@pytest.mark.parametrize(("given", "code", "path"), [
    (answer(label="false"), "answer_shape", "/label"),
    ({key: value for key, value in answer().items() if key != "differs"}, "answer_shape", "/differs"),
    ("contradiction", "answer_shape", ""),
    (answer(a_quote="the plant made 4.0 Mt of steel"), "quote_not_found", "/a_quote"),
    (answer(a_quote="the plant made 2.0 Mt of steel in 2020."), "quote_not_found", "/a_quote"),
    (answer(a_quote="0 Mt of steel in 2020."), "quote_cuts_number", "/a_quote"),
    (answer(a_quote="the plant made 3.0 Mt of ste"), "quote_cuts_word", "/a_quote"),
    (answer("agree", a_quote="output was recorded in the south."), "quote_follows_negation", "/a_quote"),
    (answer(a_quote=" "), "quote_blank", "/a_quote"),
    (answer("other_scope", differs=" "), "differs_missing", "/differs"),
    (answer(common=None), "common_missing", "/common"),
    (answer("updated", common={"subject": " ", "predicate": "made", "unit": "", "scope": ""}), "common_missing",
     "/common"),
    (answer(a_quote="In the north, the plant made"), "values_not_quoted", "/a_quote"),
])
def test_an_answer_is_refused_with_its_reason(given, code, path):
    result = RULES.check_label(pair(), given, TEXTS)

    assert result["status"] == "refused" and result["page"] is None
    assert (code, path) in [(reason["code"], reason["path"]) for reason in result["reasons"]]


def judged(claims: tuple[str, str], quotes: tuple[str, str], texts: tuple[str, str] | None = None,
           label: str = "contradiction") -> dict[str, Any]:
    """The check of an answer with these quotes about two claims, picked or not."""
    both = [claim(text, source) for text, source in zip(claims, ("web:a", "web:b"), strict=True)]
    given = answer(label, a_quote=quotes[0], b_quote=quotes[1])
    sources = dict(zip(("web:a", "web:b"), ([text] for text in texts or quotes), strict=True))
    return RULES.check_label({"id": RULES.pair_id(*both), "claims": both}, given, sources)


SHIPS = ("Emissions of ships were 3.0 Tg in 2020.", "Emissions of ships were 2.0 Tg in 2020.")


def test_a_quote_that_stops_in_front_of_a_denial_is_refused():
    claims = ("The drug lowers blood pressure.", "The drug has no effect on blood pressure.")
    texts = ("That the drug lowers blood pressure was not shown in the trial.", "The drug had no effect on blood pressure.")

    result = judged(claims, ("the drug lowers blood pressure", texts[1]), texts)

    assert (result["status"], codes(result)) == ("refused", ["quote_stops_before_negation"])


@pytest.mark.parametrize(("claims", "quotes", "notes"), [
    pytest.param(SHIPS, ("Ships emitted 3.0 teragrams in 2020.", "Ships emitted 2.0 Tg in 2020."), [], id="spelled"),
    pytest.param(SHIPS, ("| 2020 | 3.0 |", "| 2020 | 2.0 |"), ["other_unit", "other_unit"], id="table rows"),
    pytest.param(SHIPS, ("Ships emitted 3.04 Tg then.", "Ships emitted 2 Tg then."), [], id="rounded"),
    pytest.param(SHIPS, ("Ships emitted 10.4 Tg, then 3.0 Tg.", "Ships emitted 9.9 Tg, then 2.0 Tg."), [], id="more"),
    pytest.param(
        ("In Rome 33% of adults smoke.", "In Rome 20% of adults smoke."),
        ("One third of adults smoke in Rome.", "Of adults in Rome 20 per cent smoke."), ["value_in_words"],
        id="words"),
    pytest.param(
        ("The law on water was passed in 2019.", "The law on water was passed in 2018."),
        ("The law was passed in 2019 with 45 votes.", "The law was passed in 2018 with 51 votes."), [],
        id="years beside other numbers"),
    pytest.param(
        ("The balance of the glacier was -3 m.", "The balance of the glacier was -5 m."),
        ("The glacier lost 3 m.", "The glacier lost 5 m."), [], id="losses without a sign"),
])
def test_a_quote_holds_the_value_of_its_claim_however_the_unit_is_written(claims, quotes, notes):
    result = judged(claims, quotes)

    assert (result["status"], codes(result)) == ("proposed", [])
    assert [note["code"] for note in result["notes"]] == notes


@pytest.mark.parametrize(("quotes", "paths"), [
    pytest.param(("Ships emitted 2.0 Tg in 2019.", "Ships emitted 2.0 Tg in 2020."), ["/a_quote"], id="the other value"),
    pytest.param(("Ships emitted much in 2020.", "Ships emitted little in 2020."), ["/a_quote", "/b_quote"], id="none"),
    pytest.param(("Ships emitted 3.0 Tg in 2020.", "Ports took in 9 Tg of ore."), ["/b_quote"], id="something else"),
])
def test_a_quote_without_the_value_of_its_claim_is_refused(quotes, paths):
    result = judged(SHIPS, quotes)

    assert [(reason["code"], reason["path"]) for reason in result["reasons"]] == [
        ("values_not_quoted", path) for path in paths]


INFLATION = ("Inflation rose by 0.4 percentage points in September.",
             "Inflation rose by 0.2 percentage points in September.")


@pytest.mark.parametrize(("claims", "quotes", "values", "named"), [
    pytest.param(
        INFLATION,
        ("Prices rose by 3.5% in the year to September, up from 3.1%.",
         "Prices rose by 3.7% in the year to September, up from 3.5%."),
        ["0.4 percentage points", "0.2 percentage points"], ["3.5% and 3.1%", "3.7% and 3.5%"], id="percent"),
    pytest.param(
        ("The record stood for 16 years.", "The record stood for 12 years."),
        ("She held the record from 2003 to 2019.", "She held the record from 2007 to 2019."),
        ["16", "12"], ["2003 and 2019", "2007 and 2019"], id="years"),
])
def test_a_value_may_be_the_difference_of_two_numbers_of_the_quote(claims, quotes, values, named):
    result = judged(claims, quotes)

    assert (result["status"], codes(result)) == ("proposed", [])
    assert [(note["code"], note["path"]) for note in result["notes"]] == [
        ("value_from_difference", "/a_quote"), ("value_from_difference", "/b_quote")]
    for value, pair_of, note in zip(values, named, result["notes"], strict=True):
        assert note["message"].startswith(f"{value} is the difference of {pair_of},")


@pytest.mark.parametrize("quotes", [
    pytest.param(("One made 3 Mt and the other 4 Mt.", "One made 4 Mt and the other 5 Mt."), id="a sum"),
    pytest.param(("Of 14 Mt, one in 2 was made there.", "Of 18 Mt, one in 2 was made there."), id="a ratio"),
    pytest.param(("They laid 3 km of rail and made 10 Mt.", "They laid 2 km of rail and made 11 Mt."),
                 id="two measures"),
])
def test_no_other_calculation_backs_a_value(quotes):
    result = judged(("The two plants made 7 Mt.", "The two plants made 9 Mt."), quotes)

    assert codes(result) == ["values_not_quoted", "values_not_quoted"]


@pytest.mark.parametrize(("claims", "quote"), [
    pytest.param(("Support fell by 5 points.", "Support fell by 2 points."), "Support went from 41 to 36 percent.",
                 id="points from percentages"),
    pytest.param(("Output rose by 5%.", "Output rose by 2%."), "The index went from 41% to 46%.", id="percent"),
    pytest.param(("The canal grew by 5 km.", "The canal grew by 2 km."), "It grew from 7 km to 12.", id="one bare"),
])
def test_a_difference_may_be_taken_from_numbers_without_a_unit(claims, quote):
    result = judged(claims, (quote, claims[1]))

    assert (result["status"], [note["code"] for note in result["notes"]]) == ("proposed", ["value_from_difference"])


@pytest.mark.parametrize(("claim_about", "quote"), [
    pytest.param("The canal is {} km long.", "It cost $12 million, not $5 million.", id="money for length"),
    pytest.param("The canal is {} km long.", "Prices rose from 5% to 12%.", id="percentages for length"),
    pytest.param("The canal is {} km long.", "It was built from 1905 to 1912.", id="years for length"),
])
def test_a_difference_has_to_fit_the_value_of_the_claim(claim_about, quote):
    claims = (claim_about.format(7), claim_about.format(9))

    result = judged(claims, (quote, claims[1]))

    assert [(reason["code"], reason["path"]) for reason in result["reasons"]] == [("values_not_quoted", "/a_quote")]


@pytest.mark.parametrize(("claims", "quote", "named"), [
    pytest.param(("Output was 3 Mt in 2020.", "Output was 5 Mt in 2020."), "Output of plant 3 rose in 2020.", "3",
                 id="the unit nowhere"),
    pytest.param(("The plant cost 3 million euros.", "The plant cost 5 million euros."),
                 "Its 3 million tonnes cost euros.", "3 million", id="another unit behind it"),
])
def test_a_value_that_stands_with_another_unit_is_noted(claims, quote, named):
    result = judged(claims, (quote, claims[1]))

    assert result["status"] == "proposed"
    [note] = result["notes"]
    assert (note["code"], note["path"]) == ("other_unit", "/a_quote")
    assert f"as {named}, with another unit" in note["message"]


@pytest.mark.parametrize(("claims", "quote"), [
    pytest.param(SHIPS, "| year | output (Tg) |\n| 2020 | 3.0 |", id="the unit in the head of a table"),
    pytest.param(("The team has 3 boats.", "The team has 5 boats."), "The team has 3 km of rope.",
                 id="a claim without a unit"),
    pytest.param(("The sea warmed by 3 °C.", "The sea warmed by 5 °C."), "海面は3℃である。", id="a sign before Japanese"),
])
def test_a_value_with_its_unit_somewhere_or_a_claim_without_one_is_not_noted(claims, quote):
    result = judged(claims, (quote, claims[1]))

    assert (result["status"], result["notes"]) == ("proposed", [])


def test_claims_that_state_the_same_values_are_left_to_a_person_and_said_so():
    recovered = ("In 2022 the reef of Moorea recovered.", "In 2022 the reef of Moorea was still dead.")

    result = judged(recovered, recovered)

    assert (result["status"], [note["code"] for note in result["notes"]]) == ("proposed", ["same_values"])
    assert result["page"] is not None
    # Without a unit in common there is nothing to say about values.
    assert judged(("The reef is dead.", "The reef covers 40 km."), recovered)["notes"] == []


@pytest.mark.parametrize("quotes", [
    ("Coffee is popular.", "Coffee is popular."), ("Coffee is popular.", "coffee  IS popular"),
])
def test_two_equal_quotes_show_no_conflict(quotes):
    result = judged(("Coffee is liked.", "Coffee is disliked."), quotes, ("Coffee is popular.",) * 2)

    assert codes(result) == ["quotes_equal"]
    assert judged(("Coffee is liked.", "Coffee is disliked."), quotes, ("Coffee is popular.",) * 2, "agree")[
        "status"] == "proposed"


def test_quotes_with_one_value_and_contrary_words_may_contradict():
    sales = ("Sales of the firm rose 3 percent.", "Sales of the firm fell 3 percent.")

    assert judged(sales, sales)["status"] == "proposed"


def test_a_quote_that_would_end_the_frontmatter_stays_on_its_line(tmp_path):
    long = "word " * 199 + "---"

    result = judged(("Tea is good.", "Tea is bad."), (long, "Tea is bad."))

    page = tmp_path / "page.md"
    page.write_text(result["page"], encoding="utf-8")
    frontmatter, error = LINT.load_frontmatter(page)
    assert (error, frontmatter["object"], frontmatter["claims"][0]["object"]) == (None, long, "Tea is bad.")


def test_a_source_without_a_record_a_long_quote_and_a_restricted_pair_are_refused():
    assert codes(RULES.check_label(pair(), answer(), {"web:a": [FIRST]})) == ["source_unavailable"]
    long = RULES.check_label(pair(), answer("agree"), {**TEXTS, "web:a": [FIRST + " x" * (3 << 20)]})
    assert codes(long) == ["quote_too_long"]
    restricted = RULES.check_label({**pair(), "restricted": True}, answer(), TEXTS)
    assert codes(restricted) == ["restricted"]
    assert "steel" not in json.dumps(restricted)


# --------------------------------------------------------------------------- the command


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root
        for name in ("wiki/questions", "wiki/claims", "sources/normalized"):
            (root / name).mkdir(parents=True)
        (root / "research.yml").write_text("project:\n  name: Contradictions\n", encoding="utf-8")

    def record(self, name: str, body: str, **frontmatter: Any) -> None:
        metadata = {"type": "normalized_source", "source_id": f"web:{name}", "title": f"Report {name}", **frontmatter}
        (self.root / "sources" / "normalized" / f"web--{name}.md").write_text(
            "---\n" + yaml.safe_dump(metadata, sort_keys=False) + f"---\n\n{body}\n", encoding="utf-8"
        )

    def page(self, name: str, frontmatter: dict[str, Any]) -> None:
        (self.root / "wiki" / name).write_text(
            "---\n" + yaml.safe_dump(frontmatter, sort_keys=False) + "---\n\n# Page\n", encoding="utf-8"
        )

    def question(self, slug: str, entries: list[dict[str, Any]], status: str = "answered") -> None:
        self.page(f"questions/{slug}.md", {"type": "question", "status": status, "grounding": entries})

    def run(self, *arguments: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = FIND.main(["--project-root", str(self.root), *arguments])
        return code, stdout.getvalue(), stderr.getvalue()

    def document(self, *arguments: str, code: int = 0) -> dict[str, Any]:
        found, output, error = self.run(*arguments)
        assert found == code, error or output
        return json.loads(output)

    def answers(self, *rows: dict[str, Any]) -> str:
        path = self.root.parent / "answers.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return str(path)

    def files(self) -> dict[str, bytes]:
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in sorted(self.root.rglob("*")) if path.is_file()
        }


def entry(text: str, source: str, quote: str) -> dict[str, str]:
    return {"claim": text, "source_id": f"web:{source}", "quote": quote}


@pytest.fixture
def workspace(tmp_path):
    return Workspace(tmp_path / "workspace")


def steel(workspace: Workspace, **frontmatter: Any) -> None:
    workspace.record("a", FIRST, **frontmatter)
    workspace.record("b", SECOND)
    workspace.question("steel", [
        entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020."),
        entry("The north plant made 2.0 Mt of steel in 2020.", "b", "the plant made 2.0 Mt of steel in 2020."),
    ])


def test_the_command_lists_asks_checks_and_leaves_out_what_was_looked_at(workspace, tmp_path):
    steel(workspace)
    before = workspace.files()

    found = workspace.document("pairs")
    assert found["counts"] | {"pairs": 1, "claims": 2, "grounded": 2, "shown": 1} == found["counts"]
    [row] = found["pairs"]
    assert (row["reasons"], row["restricted"]) == (["other_value"], False)
    assert [one["id"] for one in row["claims"]] == [
        "wiki/questions/steel.md grounding[0]", "wiki/questions/steel.md grounding[1]"]
    asked = workspace.document("request", "--pair", row["pair"])
    assert [request["pair"] for request in asked["requests"]] == [row["pair"]]
    assert workspace.document("request")["requests"] == asked["requests"]

    answers = workspace.answers({"pair": row["pair"], "model": "a-model", "answer": answer()})
    checked = workspace.document("check", "--answers", answers)
    [result] = checked["results"]
    assert (result["status"], result["model"], checked["counts"]) == (
        "proposed", "a-model", {"proposed": 1, "refused": 0})
    assert result["page_path"] == f"wiki/claims/contradiction-{row['pair']}.md"
    assert workspace.files() == before

    results = tmp_path / "checked.json"
    results.write_text(json.dumps(checked), encoding="utf-8")
    again = workspace.document("pairs", "--known", str(results))
    assert (again["counts"]["known"], again["pairs"]) == (1, [])
    assert workspace.document("request", "--known", str(results))["requests"] == []


def test_the_filed_page_is_a_claim_conflict_that_lint_reports(workspace):
    steel(workspace)
    [row] = workspace.document("pairs")["pairs"]
    answers = workspace.answers({"pair": row["pair"], "answer": answer()})
    [result] = workspace.document("check", "--answers", answers)["results"]

    (workspace.root / result["page_path"]).write_text(result["page"], encoding="utf-8")
    files = LINT.markdown_files(workspace.root / "wiki")
    results: dict[str, Any] = {"issues": [], "stats": {}}
    LINT.check_claims(workspace.root, workspace.root / "wiki", files, results)

    assert [issue["category"] for issue in results["issues"]] == ["claim_conflict"]
    # What lint reports is compared with nothing.
    after = workspace.document("pairs")
    assert (after["counts"]["structured"], after["counts"]["claims_in_conflict"]) == (2, 2)
    assert {one["kind"] for pair in after["pairs"] for one in pair["claims"]} == {"grounded"}


def test_a_structured_claim_is_compared_and_comes_with_passages(workspace):
    workspace.record("a", FIRST)
    workspace.record("b", SECOND)
    workspace.question("steel", [
        entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020.")])
    workspace.page("claims/south.md", {
        "type": "claim", "source_ids": ["web:b"], "subject": "North plant", "predicate": "made steel",
        "object": "in 2020", "value": 2.0, "unit": "Mt", "scope": "north",
    })

    [row] = workspace.document("pairs")["pairs"]

    assert row["claims"][1] == {
        "id": "wiki/claims/south.md", "kind": "structured", "question": None, "sources": ["web:b"],
        "text": "North plant made steel in 2020 2 Mt (north)",
    }
    [request] = workspace.document("request", "--pair", row["pair"])["requests"]
    assert request["b"]["quotes"] == []
    assert [passage["source"] for passage in request["b"]["passages"]] == ["web:b"]
    assert "2.0 Mt of steel" in request["b"]["passages"][0]["text"]


@pytest.mark.parametrize("where", ["record", "manifest", "workspace"])
def test_no_text_of_a_restricted_source_is_shown(workspace, where):
    steel(workspace, **({"export_eligible": False} if where == "record" else {}))
    if where == "manifest":
        (workspace.root / "sources" / "manifest.jsonl").write_text(
            json.dumps({"id": "web:a", "retrieval_eligible": False}) + "\n", encoding="utf-8")
    if where == "workspace":
        (workspace.root / "research.yml").write_text("evidence_usage:\n  state_id: usage\n", encoding="utf-8")

    outputs = []
    found = workspace.document("pairs")
    [row] = found["pairs"]
    assert row["restricted"] is True and found["counts"]["restricted"] == 1
    assert row["claims"][0]["text"] is None
    assert (row["claims"][1]["text"] is None) == (where == "workspace")
    answers = workspace.answers({"pair": row["pair"], "answer": answer()})
    for arguments in (("pairs",), ("pairs", "--format", "text"), ("request",), ("request", "--pair", row["pair"]),
                      ("check", "--answers", answers), ("check", "--answers", answers, "--format", "text")):
        outputs.append("".join(workspace.run(*arguments)[1:]))

    assert "3.0 Mt" not in "".join(outputs)
    assert json.loads(outputs[2]) | {"requests": []} == json.loads(outputs[2])
    asked = workspace.document("request", "--pair", row["pair"], code=1)
    assert asked["not_sent"] == [{"pair": row["pair"], "reason": "restricted"}]
    [result] = workspace.document("check", "--answers", answers, code=1)["results"]
    assert codes(result) == ["restricted"] and result["quotes"] == []


def test_a_workspace_without_claims_has_no_pairs(workspace):
    workspace.question("open", [entry("Unused.", "a", "Unused.")], status="open")

    found = workspace.document("pairs")

    assert (found["counts"]["claims"], found["pairs"]) == (0, [])
    assert workspace.document("request") == {
        "schema_version": "find-contradictions-requests/v1", "requests": [], "not_sent": []}


def test_what_cannot_be_compared_is_named_without_its_text(workspace):
    steel(workspace)
    (workspace.root / "wiki" / "questions" / "broken.md").write_text("---\n: secret: [\n---\n", encoding="utf-8")
    workspace.question("shape", [{"claim": "Secret claim.", "source_id": "web:a"}])
    workspace.question("anchored", [
        {"claim": "Anchored.", "source_id": "web:a", "anchor": {"pointer": "/x", "expected": "1"}}])

    code, output, _ = workspace.run("pairs")

    assert code == 0 and "secret" not in output.lower()
    assert json.loads(output)["left_out"] == {
        "pages_unreadable": ["wiki/questions/broken.md"], "grounding_invalid": ["wiki/questions/shape.md"],
        "claims_without_quote": 1,
    }
    text = workspace.run("pairs", "--format", "text")[1]
    assert "left out, grounding_invalid: wiki/questions/shape.md" in text
    assert "left out, claims_without_quote: 1" in text


def test_an_answer_for_a_claim_that_changed_is_refused(workspace):
    steel(workspace)
    [row] = workspace.document("pairs")["pairs"]
    workspace.question("steel", [
        entry("The north plant made 3.1 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020."),
        entry("The north plant made 2.0 Mt of steel in 2020.", "b", "the plant made 2.0 Mt of steel in 2020."),
    ])
    answers = workspace.answers({"pair": row["pair"], "answer": answer()})

    [result] = workspace.document("check", "--answers", answers, code=1)["results"]
    asked = workspace.document("request", "--pair", row["pair"], code=1)

    assert codes(result) == ["pair_unknown"]
    assert asked["not_sent"] == [{"pair": row["pair"], "reason": "pair_unknown"}]


def zinc(workspace: Workspace) -> None:
    """A restricted pair that ranks first, and an open one."""
    workspace.record("s", "Zinc mines.", export_eligible=False)
    workspace.record("t", "Coal use in Chile was 3 Mt in total.")
    workspace.record("u", "Coal demand of Chile was 5 Mt overall.")
    workspace.question("zinc", [
        entry("Zinc mine output was 1 Mt.", "s", "Zinc mines."),
        entry("Zinc mine output was 2 Mt.", "s", "Zinc mines."),
    ])
    workspace.question("coal", [
        entry("Coal use in Chile was 3 Mt in total.", "t", "Coal use in Chile was 3 Mt in total."),
        entry("Coal demand of Chile was 5 Mt overall.", "u", "Coal demand of Chile was 5 Mt overall."),
    ])


def test_restricted_pairs_come_last_and_take_no_place_of_others(workspace):
    zinc(workspace)

    with mock.patch.object(FIND, "MOST_SHOWN", 1):
        found = workspace.document("pairs")

    assert [(pair["restricted"], pair["claims"][0]["question"]) for pair in found["pairs"]] == [(False, "coal")]
    assert (found["counts"]["restricted"], found["counts"]["not_shown"]) == (1, 1)
    assert [pair["restricted"] for pair in workspace.document("pairs")["pairs"]] == [False, True]


def test_pairs_of_one_question(workspace):
    zinc(workspace)

    found = workspace.document("pairs", "--question", "coal")

    assert [pair["claims"][0]["question"] for pair in found["pairs"]] == ["coal"]
    assert found["counts"]["pairs"] == 1
    code, output, error = workspace.run("pairs", "--question", "gold")
    assert (code, output, json.loads(error)["error_code"]) == (2, "", "QUESTION_UNKNOWN")


def test_any_two_claims_can_be_asked_about_and_answered(workspace):
    workspace.record("a", "The reef recovered.")
    workspace.record("b", "Taxes rose.")
    workspace.question("reef", [entry("The reef recovered.", "a", "The reef recovered.")])
    workspace.question("tax", [entry("Taxes rose.", "b", "Taxes rose.")])
    assert workspace.document("pairs")["pairs"] == []
    identity = RULES.pair_id(*FIND.Workspace(workspace.root).claims)

    [request] = workspace.document("request", "--pair", identity)["requests"]
    given = answer("unrelated", a_quote="The reef recovered.", b_quote="Taxes rose.")
    [result] = workspace.document("check", "--answers", workspace.answers({"pair": identity, "answer": given}))["results"]

    assert request["a"]["claim"] == "The reef recovered."
    assert (result["status"], codes(result)) == ("proposed", [])


def test_the_request_gives_the_title_and_date_of_each_source(workspace):
    workspace.record("a", FIRST, date="2023-05-01")
    workspace.record("b", SECOND, academic={"publication_year": 2024})
    workspace.question("steel", [
        entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020."),
        entry("The north plant made 2.0 Mt of steel in 2020.", "b", "the plant made 2.0 Mt of steel in 2020."),
    ])

    [request] = workspace.document("request")["requests"]

    assert request["a"]["sources"] == [
        {"source": "web:a", "title": "Report a", "date": "2023-05-01", "effective_date": None}]
    assert request["b"]["sources"] == [{"source": "web:b", "title": "Report b", "date": "2024", "effective_date": None}]
    assert "updated needs a later date" in request["instructions"]


def test_dates_come_from_what_a_delivery_recorded(workspace):
    workspace.record("a", FIRST, provenance={"publication_date": "2024-03-01"})
    workspace.record("b", SECOND)
    (workspace.root / "sources" / "manifest.jsonl").write_text(json.dumps({
        "id": "web:b", "provenance": {"publication_date": "2024-12-01", "effective_date": "2025-01-01"},
    }) + "\n", encoding="utf-8")
    workspace.question("steel", [
        entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020."),
        entry("The north plant made 2.0 Mt of steel in 2020.", "b", "the plant made 2.0 Mt of steel in 2020."),
    ])

    [request] = workspace.document("request")["requests"]

    assert [(side["sources"][0]["date"], side["sources"][0]["effective_date"]) for side in (
        request["a"], request["b"])] == [("2024-03-01", None), ("2024-12-01", "2025-01-01")]


@pytest.mark.parametrize(("date", "notes"), [(None, ["dates_unknown"]), ("2024-05-01", [])])
def test_an_update_without_a_date_on_a_side_is_noted(workspace, date, notes):
    steel(workspace, date="2023-05-01")
    workspace.record("b", SECOND, **({"date": date} if date else {}))
    [row] = workspace.document("pairs")["pairs"]
    answers = workspace.answers({"pair": row["pair"], "answer": answer("updated")})

    [result] = workspace.document("check", "--answers", answers)["results"]

    assert (result["status"], [note["code"] for note in result["notes"]]) == ("proposed", notes)
    assert all(note["message"].startswith("For claim b no source has a date") for note in result["notes"])


def test_a_claim_that_answers_two_questions_keeps_the_pairs_of_both(workspace):
    steel(workspace)
    first = entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020.")
    workspace.question("earlier", [first])

    for question in ("earlier", "steel"):
        [found] = workspace.document("pairs", "--question", question)["pairs"]
        assert question in [one["question"] for one in found["claims"]]
        assert len(workspace.document("request", "--question", question)["requests"]) == 1


def test_dates_given_together_are_read(workspace):
    workspace.record("a", FIRST, date_metadata={"publication_date": "2023-01-15"})
    workspace.record("b", SECOND, provenance={
        "date_metadata": {"publication_date": "2024-01-15", "effective_date": "2024-02-01"}})
    workspace.question("steel", [
        entry("The north plant made 3.0 Mt of steel in 2020.", "a", "the plant made 3.0 Mt of steel in 2020."),
        entry("The north plant made 2.0 Mt of steel in 2020.", "b", "the plant made 2.0 Mt of steel in 2020."),
    ])

    [request] = workspace.document("request")["requests"]

    assert [(side["sources"][0]["date"], side["sources"][0]["effective_date"]) for side in (
        request["a"], request["b"])] == [("2023-01-15", None), ("2024-01-15", "2024-02-01")]


def test_a_pair_and_a_question_cannot_be_asked_for_together(workspace):
    zinc(workspace)
    [row] = workspace.document("pairs", "--question", "coal")["pairs"]

    with pytest.raises(SystemExit) as refused:
        workspace.run("request", "--pair", row["pair"], "--question", "zinc")

    assert refused.value.code == 2


def test_the_skill_says_that_without_a_request_nothing_is_checked(workspace):
    skill = (SCRIPTS.parent / "skills" / "research-verify.md").read_text(encoding="utf-8")
    assert "If `request` gives no request, there is nothing to answer: do not run `check`." in " ".join(skill.split())


def test_requests_of_one_question(workspace):
    zinc(workspace)

    [request] = workspace.document("request", "--question", "coal")["requests"]

    assert request["a"]["claim"].startswith("Coal")


def test_the_commands_of_the_verification_skill_run_as_written(workspace):
    steel(workspace)
    shutil.copytree(SCRIPTS, workspace.root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    skill = (SCRIPTS.parent / "skills" / "research-verify.md").read_text(encoding="utf-8")
    [block] = [part for part in re.findall(r"```bash\n(.*?)```", skill, re.DOTALL) if "find_contradictions" in part]
    commands = block.replace("<slug>", "steel").strip().split("\n")
    environment = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}

    def ran(command: str) -> None:
        done = subprocess.run(["bash", "-c", command], cwd=workspace.root, env=environment, capture_output=True,
                              text=True, timeout=120, check=False)
        assert done.returncode == 0, f"{command}: {done.stderr}"

    for command in commands[:-1]:
        ran(command)
    folder = workspace.root / "runs" / "contradictions"
    [request] = json.loads((folder / "steel-requests.json").read_text(encoding="utf-8"))["requests"]
    (folder / "steel-answers.jsonl").write_text(
        json.dumps({"pair": request["pair"], "model": "a-model", "answer": answer()}) + "\n", encoding="utf-8")
    ran(commands[-1])

    [result] = json.loads((folder / "steel-checked-1.json").read_text(encoding="utf-8"))["results"]
    assert result["status"] == "proposed"


def test_the_text_output_writes_control_characters_out(workspace):
    workspace.record("a", "Dam.")
    workspace.question("dam", [
        entry("The dam holds 30 km of water.", "a", "Dam."),
        entry("The dam holds 70 km of water.\x1b]0;x\x07\u202e", "a", "Dam."),
    ])

    for command in ("pairs", "request"):
        output = workspace.run(command, "--format", "text")[1]
        assert "\\x1b]0;x\\x07\\u202e" in output
        assert not {"\x1b", "\x07", "\u202e"} & set(output)


@pytest.mark.parametrize(("name", "content"), [
    ("--answers", "not json\n"), ("--answers", '{"pair": 1, "answer": {}}\n'), ("--answers", "[1]\n"),
    ("--answers", "\n"), ("--known", "not json"), ("--known", '{"results": [1]}'), ("--known", None),
    ("--known", '{"results": {}}'), ("--known", '{"results": [{"status": "proposed", "pair": 5}]}'),
])
def test_a_file_that_cannot_be_used_is_refused(workspace, tmp_path, name, content):
    steel(workspace)
    path = tmp_path / "given"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    command = "check" if name == "--answers" else "pairs"

    code, output, error = workspace.run(command, name, str(path))

    assert (code, output) == (2, "")
    assert json.loads(error)["error_code"] == "VALUE_INVALID"


def test_a_directory_that_is_no_workspace_is_refused(tmp_path):
    code, output, error = Workspace.run(type("Root", (), {"root": tmp_path})(), "pairs")

    assert (code, output) == (2, "")
    assert json.loads(error)["error_code"] == "CONFIG_MISSING"
