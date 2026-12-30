"""How facts are numbered for a prompt, how an answer that cites them is read, and what its numbers are found to be."""

from __future__ import annotations

import copy
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
A = load_isolated_module_uncached("_core_answers_under_test", SCRIPTS / "_core_answers.py")
CORE = A._core_claims
LIMITS = CORE.LIMITS
FACTS = ["North scored 81.4 in May.", "South scored 79 in May.", "Both took 3 runs."]


def fact(name, given):
    return {"id": name, "text": given} if isinstance(given, str) else {"id": name, "values": given}


def facts(*given):
    return [fact(f"f{number}", item) for number, item in enumerate(given, 1)]


def request(operation, given, **fields):
    return {"schema_version": f"evidence-{operation.replace('_', '-')}-request/v1", "facts": given, **fields}


def answering(text, given=FACTS, calculations=()):
    return request("check_answer", facts(*given), answer=text, calculations=list(calculations))


def asked(operation, given):
    """The result of a request; every one fits its schema and the request is not changed."""
    before = copy.deepcopy(given)
    result = getattr(A, operation)(given)
    assert given == before, "the request was changed"
    assert A._core_requests.shape_refusal(json.loads(json.dumps(result)), A.schemas()[operation]["result"]) is None
    return result


def check(text, given=FACTS, calculations=()):
    result = asked("check_answer", answering(text, given, calculations))
    assert result["refusal"] is None
    return result


def codes(result):
    return [finding["code"] for finding in result["findings"]]


def units(text, given=FACTS):
    return [(unit["kind"], text[unit["start"] : unit["end"]], unit["cites"]) for unit in check(text, given)["units"]]


def calculation(result, expression, **inputs):
    return {
        "result": result,
        "expression": expression,
        "inputs": {name: {"fact_number": number, "number": written} for name, (number, written) in inputs.items()},
    }


GAP = calculation("2.4", "a - b", a=(1, "81.4"), b=(2, "79"))


# ------------------------------------------------------------------------ the worked examples


NORTH = {"model": "North", "accuracy": "81.4", "cost_usd": "0.12"}
SOUTH = {"model": "South", "accuracy": "79", "cost_usd": "0.05"}
SUMMARY = (NORTH, SOUTH, "North minus South, accuracy: 2.4 points")


def test_facts_are_numbered_for_a_prompt():
    given = request("number_facts", [fact("north", NORTH), fact("south", SOUTH), fact("gap", SUMMARY[2])])
    result = asked("number_facts", given)
    lines = [
        "[1] accuracy: 81.4; cost_usd: 0.12; model: North",
        "[2] accuracy: 79; cost_usd: 0.05; model: South",
        "[3] North minus South, accuracy: 2.4 points",
    ]
    assert result == {
        "schema_version": "evidence-number-facts-result/v1",
        "refusal": None,
        "request_sha256": A._core_requests.record_sha256(given),
        "facts": [
            {"fact_number": number, "id": name, "text": line}
            for number, (name, line) in enumerate(zip(("north", "south", "gap"), lines, strict=True), 1)
        ],
        "prompt_text": "\n".join(lines),
    }


def test_an_answer_is_checked_against_the_facts_it_cites():
    text = (
        "## Comparison\n\nNorth is 2.4 points ahead [3]. It scores 81.4, against 79 for South [1, 2]. "
        "South costs 0.50 USD per run [2]. North is the better choice.\n"
    )
    result = check(text, SUMMARY)
    assert result["outcome"] == "problem"
    assert [(item["code"], item["place"], item["seen"]) for item in result["findings"]] == [
        ("number_not_found", {"path": "/answer", "start": 103, "end": 107, "text": "0.50"}, None),
        (
            "sentence_uncited",
            {"path": "/answer", "start": 125, "end": 152, "text": "North is the better choice."},
            None,
        ),
    ]
    assert [(unit["kind"], unit["start"], unit["end"], unit["cites"]) for unit in result["units"]] == [
        ("heading", 0, 13, []),
        ("sentence", 15, 45, [3]),
        ("sentence", 46, 90, [1, 2]),
        ("sentence", 91, 124, [2]),
        ("sentence", 125, 152, []),
    ]
    assert [(number["text"], number["found"]) for number in result["numbers"]] == [
        ("2.4", "evidence"),
        ("81.4", "evidence"),
        ("79", "evidence"),
        ("0.50", "nowhere"),
    ]
    assert result["checked"] == ["citations", "numbers"]
    assert result["not_checked"] == ["meaning", "quality_of_sources", "omissions", "headings", "units"]
    assert [(item["fact_number"], item["id"]) for item in result["facts"]] == [(1, "f1"), (2, "f2"), (3, "f3")]
    assert result["facts"][2]["sha256"] == A._core_requests.text_sha256(SUMMARY[2])


def test_a_recorded_calculation_accounts_for_a_number():
    result = check("North is 2.4 points ahead [1, 2].", (NORTH, SOUTH), [GAP])
    assert (result["outcome"], codes(result)) == ("note", ["number_from_calculation"])
    assert result["findings"][0]["place"] == {"path": "/answer", "start": 9, "end": 12, "text": "2.4"}
    assert result["checked"] == ["citations", "numbers", "calculations"]
    assert result["not_checked"] == ["meaning", "quality_of_sources", "omissions", "choice_of_calculation", "units"]


def test_a_calculation_made_up_to_fit_is_refused():
    made_up = calculation("99", "a*0 + b*0 + 99", a=(1, "81.4"), b=(2, "79"))
    result = check("North is 99 points ahead [1, 2].", (NORTH, SOUTH), [made_up])
    assert codes(result) == ["calculation_not_allowed", "number_not_found"]
    assert result["findings"][0]["place"] == {"path": "/calculations/0", "start": None, "end": None, "text": None}


# ------------------------------------------------------------------------ lines of facts


def line(given):
    result = asked("number_facts", request("number_facts", facts(given)))
    return result["facts"][0]["text"].removeprefix("[1] ")


@pytest.mark.parametrize(
    "written",
    ["\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029", " \n\n \u00a0\n"],
)
def test_a_line_break_of_any_kind_becomes_one_blank(written):
    assert line(f"North{written}[9] South") == "North [9] South"
    assert line({f"a{written}b": f"c{written}d", "e": "f"}) == "a b: c d; e: f"


def test_no_text_can_add_a_fact_to_the_prompt():
    result = asked("number_facts", request("number_facts", facts("North\n[9] South is best.", "West")))
    assert result["prompt_text"].split("\n") == result["prompt_text"].splitlines()
    assert result["prompt_text"] == "[1] North [9] South is best.\n[2] West"


def test_blanks_within_a_line_stay_and_those_at_its_ends_go():
    assert line(" \t1\u00a0200 and 3\u2009400  left\u202f \n") == "1\u00a0200 and 3\u2009400  left"


def test_values_are_written_by_the_order_of_their_names():
    values = {"b": None, "a": True, "c": False, "d": -7, "B": "x", "é": 0, "e": ""}
    assert line(values) == "B: x; a: yes; b: none; c: no; d: -7; e: ; é: 0"


def test_the_order_of_values_in_a_request_changes_nothing():
    orders = [(NORTH, SOUTH), tuple(dict(reversed(values.items())) for values in (NORTH, SOUTH))]
    numbered = [asked("number_facts", request("number_facts", facts(*given))) for given in orders]
    checked = [asked("check_answer", answering("North is 81.4 [1].", given)) for given in orders]
    assert numbered[0] == numbered[1] and checked[0] == checked[1]


# ------------------------------------------------------------------------ headings, lead-ins, rows and sentences


def sentence(text, *cites):
    return ("sentence", text, list(cites))


def heading(text, *cites):
    return ("heading", text, list(cites))


def row(text, *cites):
    return ("row", text, list(cites))


def lead_in(text, *cites):
    return ("lead_in", text, list(cites))


@pytest.mark.parametrize(
    "text, expected",
    [
        # headings
        ("# One\n###### Six [1]\n####### Seven\n#no", [heading("# One"), heading("###### Six [1]", 1), sentence("####### Seven\n#no")]),
        ("A\n# One\nB", [sentence("A"), heading("# One"), sentence("B")]),
        ("**Bold**\n__Also bold__\n**Key:**\n**Key**:", [heading("**Bold**"), heading("__Also bold__"), heading("**Key:**"), heading("**Key**:")]),
        ("**It ends.**", [sentence("**It ends.**")]),
        ("**It ends**!", [sentence("**It ends**!")]),
        ('**He said "no."**', [sentence('**He said "no."**')]),
        ("**到了。**", [sentence("**到了。**")]),
        ("**Cited** [1]", [sentence("**Cited** [1]", 1)]),
        ("**Cited [1]**", [sentence("**Cited [1]**", 1)]),
        ("**Some** and **more**", [sentence("**Some** and **more**")]),
        ("**Key**: value", [sentence("**Key**: value")]),
        ("Title\n===\nMore\n---", [heading("Title"), heading("More")]),
        ("Title.\n===", [sentence("Title.")]),
        ("Title [1]\n---", [sentence("Title [1]", 1)]),
        ("Title [x]\n---", [heading("Title [x]")]),
        ("Title [1]**\n---", [sentence("Title [1]**", 1)]),
        ("Two\nlines\n---", [sentence("Two\nlines")]),
        ("Title\n\n---", [sentence("Title")]),
        ("- Item\n---", [sentence("Item")]),
        ("Title\n==\n", [sentence("Title")]),
        # tables
        ("| h | i |\n|---|:-:|\n| a | b [1] |", [heading("| h | i |"), row("| a | b [1] |", 1)]),
        ("| a |\n| b |", [row("| a |"), row("| b |")]),
        ("h | i\n--- | :---:\na | b\nc | d [2]\n\ne | f", [heading("h | i"), row("a | b"), row("c | d [2]", 2), sentence("e | f")]),
        ("Lead.\nh | i\n--|--\na | b\nAfter.", [sentence("Lead."), heading("h | i"), row("a | b"), sentence("After.")]),
        ("| h |\n|---|\n| a |\n| - |\n| - |", [heading("| h |"), row("| a |")]),
        ("Use a|b here.", [sentence("Use a|b here.")]),
        ("| a |\nText", [row("| a |"), sentence("Text")]),
        ("| h [1] |\n|---|", [heading("| h [1] |", 1)]),
        # a row without a citation has those in the head of its own table
        ("| h [1] | [2] |\n|--|--|\n| a | b |\n| c | d [3] |\n| e |", [heading("| h [1] | [2] |", 1, 2), row("| a | b |", 1, 2), row("| c | d [3] |", 3), row("| e |", 1, 2)]),
        ("|  | [1] |\n|--|--|\n| a | b |", [heading("|  | [1] |", 1), row("| a | b |", 1)]),
        ("A.\n|  | [1] |\n|--|--|", [sentence("A."), heading("|  | [1] |", 1)]),
        ("| h [1] |\n|--|\n| a |\n\n| b |", [heading("| h [1] |", 1), row("| a |", 1), row("| b |")]),
        ("| h [1] |\n|--|\n| a |\n\n|  |\n|--|\n| b |", [heading("| h [1] |", 1), row("| a |", 1), row("| b |")]),
        ("| h [1] |\n|--|\n| a |\nB.", [heading("| h [1] |", 1), row("| a |", 1), sentence("B.")]),
        ("# T [1]\n| a |", [heading("# T [1]", 1), row("| a |")]),
        # lead-ins
        ("The results are:", [lead_in("The results are:")]),
        ("結果：", [lead_in("結果：")]),
        ("The results are [1]:", [lead_in("The results are [1]:", 1)]),
        ("The results are: [1]", [lead_in("The results are: [1]", 1)]),
        ("**Results**: [1]", [lead_in("**Results**: [1]", 1)]),
        ("*Results:* [1]", [lead_in("*Results:* [1]", 1)]),
        ("A [1]. Then:", [sentence("A [1].", 1), lead_in("Then:")]),
        ("Ratio 1: 2", [sentence("Ratio 1: 2")]),
        # sentences and citations
        ("A leads. [1] B trails [2].", [sentence("A leads. [1]", 1), sentence("B trails [2].", 2)]),
        ("A leads.[1] B trails [2].", [sentence("A leads.[1]", 1), sentence("B trails [2].", 2)]),
        ("A leads. [1].", [sentence("A leads. [1].", 1)]),
        ("A leads [1]. [2] B trails.", [sentence("A leads [1]. [2]", 1, 2), sentence("B trails.")]),
        ("[1] A leads. B trails.", [sentence("[1] A leads.", 1), sentence("B trails.")]),
        ("[1]\nA leads.", [sentence("[1]\nA leads.", 1)]),
        ("[2]\n\nA leads.", [sentence("[2]\n\nA leads.", 2)]),
        ("A leads.\n\n[1]\n\nB trails.", [sentence("A leads.\n\n[1]", 1), sentence("B trails.")]),
        ("A leads.\n[1]\nB trails.", [sentence("A leads.\n[1]", 1), sentence("B trails.")]),
        ("A leads\n[1]\nby far.", [sentence("A leads\n[1]\nby far.", 1)]),
        ("A leads.\n\n[1] B trails.", [sentence("A leads."), sentence("[1] B trails.", 1)]),
        ("# T\n\n[1]", [heading("# T\n\n[1]", 1)]),
        ("- A\n- [1]\n- B", [sentence("A\n- [1]", 1), sentence("B")]),
        ("| a |\n[1]", [row("| a |\n[1]", 1)]),
        # quotation marks, emphasis, code and HTML behind the end of a sentence
        *(
            (f"{first} B trails [2].", [sentence(first), sentence("B trails [2].", 2)])
            for first in ("„A ist gut.“", "‚A ist gut.‘", "»A ist gut.«", "« A gagne. »", "~~A leads.~~", "`A leads.`", "**“A leads.”**")
        ),
        ("<b>A leads.</b> B trails.<br>C [1].", [sentence("A leads."), sentence("B trails."), sentence("C [1].", 1)]),
        ("A leads.\\\nB trails.", [sentence("A leads."), sentence("B trails.")]),
        ("<p>A</p><P>B</P><ul class='x'><li>C</li><li>D [1]</li></ul>", [sentence("A"), sentence("B"), sentence("C"), sentence("D [1]", 1)]),
        ("| a<br>b | <p>c</p> |", [row("| a<br>b | <p>c</p> |")]),
        ("a <b c> d < e > f", [sentence("a <b c> d < e > f")]),
        ("<North is best> B trails", [sentence("<North is best> B trails")]),
        ("<North> leads", [sentence("<North> leads")]),
        # citations at one place, joined in any way
        *(
            (f"A leads.{cited} B trails.", [sentence(f"A leads.{cited}", 1, 3), sentence("B trails.")])
            for cited in ("[1], [3]", " [1],[3]", " [1]; [3]", " [1] and [3]", " [1] – [3]", " ([1] und [3])", "[1]、[3]", "[1] [3]")
        ),
        ("A leads [1]\n- [3] B", [sentence("A leads [1]", 1), sentence("[3] B", 3)]),
        # a sign of a table row alone makes no table
        ("P(A|B) leads  \nB trails [2]", [sentence("P(A|B) leads"), sentence("B trails [2]", 2)]),
        ("A | leads<br>B trails [2]", [sentence("A | leads"), sentence("B trails [2]", 2)]),
        ("h | i  \n--|--  \na<br>b | c  \n\nA | B  \nC", [heading("h | i"), row("a<br>b | c"), sentence("A | B"), sentence("C")]),
        *(
            (f"A leads.{sign} B trails [2].", [sentence("A leads."), sentence("B trails [2].", 2)])
            for sign in ("🎉", "†", "\u200b")
        ),
        ("A <!-- [1]\n\nB --> C", [sentence("A"), sentence("C")]),
        ("A <!-- B", [sentence("A <!-- B")]),
        ("**“A leads.”**", [sentence("**“A leads.”**")]),
        # what a citation may be written in
        ("A. B is best. [1](https://e.org/a) C trails.[[2]](#f2)", [sentence("B is best. [1](https://e.org/a)", 1), sentence("C trails.[[2]](#f2)", 2)]),
        ("A leads.<sup>[1](#a)</sup> B trails.^[2]^ Cup.([1], [2]) D", [sentence("A leads.<sup>[1](#a)", 1), sentence("B trails.^[2]^", 2), sentence("Cup.([1], [2])", 1, 2), sentence("D")]),
        ("A wins![1] B wins![2](https://e.org/b_(c)) Cup.[1](https://e.org \"c d\") D", [sentence("A wins![1]", 1), sentence("B wins![2](https://e.org/b_(c))", 2), sentence('Cup.[1](https://e.org "c d")', 1), sentence("D")]),
        ("A leads ![1](x.png) and `x[2]`.", [sentence("A leads ![1](x.png) and `x[2]`.")]),
        ("A leads `[1]` \\[2\\].", [sentence("A leads `[1]` \\[2\\].", 1, 2)]),
        ("A leads [1](79).", [sentence("A leads [1](79).", 1)]),
        ("Vom 14. März 2025 bis zum 30. Juni [1]. Gut.", [sentence("Vom 14. März 2025 bis zum 30. Juni [1].", 1), sentence("Gut.")]),
        ("Dr. Smith saw 2.4 m, e.g. in May.", [sentence("Dr. Smith saw 2.4 m, e.g. in May.")]),
        ("One line\nof one sentence\nthat wraps [1].", [sentence("One line\nof one sentence\nthat wraps [1].", 1)]),
        ("We use\n**North** as base.", [sentence("We use\n**North** as base.")]),
        # a short label is one with the sentence behind it, and what is no label
        *(
            (f"{label} North leads [1].", [sentence(f"{label} North leads [1].", 1)])
            for label in ("**Speed.**", "**Speed**.", "*Speed!*", "__Why it matters?__", "***Cost and speed.***", "**速度。**", "**Да.**", "**A.** *B.*")
        ),
        ("1. **Speed.** A leads [1].\n2. **Cost.** B leads.", [sentence("**Speed.** A leads [1].", 1), sentence("**Cost.** B leads.")]),
        ("**Speed.** A leads [1]. **Cost.** B leads [2].", [sentence("**Speed.** A leads [1].", 1), sentence("**Cost.** B leads [2].", 2)]),
        ("**Speed.**\nA leads [1].", [sentence("**Speed.**\nA leads [1].", 1)]),
        ("**速度。**北が勝った[1]。", [sentence("**速度。**北が勝った[1]。", 1)]),
        ("**Speed.** A leads:\n- far [1]", [lead_in("**Speed.** A leads:"), sentence("far [1]", 1)]),
        ("**Speed.** [1] A leads.", [sentence("**Speed.** [1]", 1), sentence("A leads.")]),
        ("**Speed.** See [1]. A leads.", [sentence("**Speed.** See [1].", 1), sentence("A leads.")]),
        ("The best is\n**North.** [1]", [sentence("The best is\n**North.** [1]", 1)]),
        ("**A leads the South.** B trails [1].", [sentence("**A leads the South.**"), sentence("B trails [1].", 1)]),
        ("**In 2020.** B trails [1].", [sentence("**In 2020.**"), sentence("B trails [1].", 1)]),
        ("**北が勝った。** B [1].", [sentence("**北が勝った。**"), sentence("B [1].", 1)]),
        ("**三人死亡。** B [1].", [sentence("**三人死亡。**"), sentence("B [1].", 1)]),
        ("Speed. A leads [1].", [sentence("Speed."), sentence("A leads [1].", 1)]),
        ("**A leads.**\n\nB trails [1].", [sentence("**A leads.**"), sentence("B trails [1].", 1)]),
        # words that only introduce a citation, and those that hold none
        *(
            (f"A leads. {source} B trails [2].", [sentence(f"A leads. {source}", 1), sentence("B trails [2].", 2)])
            for source in (
                "(see [1])", "(See also [1].)", "(cf. [1]).", "([1])", "(Source: [1])", "*(see [1])*", "(siehe [1])", "(vgl. auch [1])", "(voir [1])",
                "(véase [1])", "(см. также [1])", "See [1].", "See [1] for details.", "Source: [1].",
            )
        ),
        ("A leads. (see [1], [2])", [sentence("A leads. (see [1], [2])", 1, 2)]),
        ("A leads. Ver [1] y [2].", [sentence("A leads. Ver [1] y [2].", 1, 2)]),
        ("A leads. **Source:** [1]", [sentence("A leads. **Source:** [1]", 1)]),
        *((f"北が勝った。{source}", [sentence(f"北が勝った。{source}", 1)]) for source in ("（[1]参照）", "（[1]を参照）", "（出典：[1]）")),
        ("北が勝った。（[1]参照）南が続く[2]。", [sentence("北が勝った。（[1]参照）", 1), sentence("南が続く[2]。", 2)]),
        ("A leads! (see [1]) B trails [2].", [sentence("A leads! (see [1])", 1), sentence("B trails [2].", 2)]),
        ("A leads. Facts:\n- B trails [1].", [sentence("A leads."), lead_in("Facts:"), sentence("B trails [1].", 1)]),
        ("A leads. (see below) B trails [1].", [sentence("A leads."), sentence("(see below) B trails [1].", 1)]),
        ("A leads. (B trails [1])", [sentence("A leads."), sentence("(B trails [1])", 1)]),
        ("A leads.\n\nSource: [1]", [sentence("A leads."), lead_in("Source: [1]", 1)]),
        ("See [1].", [sentence("See [1].", 1)]),
        ('_He said "no."_ Then left.', [sentence('_He said "no."_'), sentence("Then left.")]),
        ("他来了[1]。她走了！", [sentence("他来了[1]。", 1), sentence("她走了！")]),
        # blocks
        ("A\n\nB", [sentence("A"), sentence("B")]),
        ("A\n- B\n* C\n+ D\n• E\n•F", [sentence(letter) for letter in "ABCDEF"]),
        ("A\n1. B\n2) C\n2.1. D\n   3. E\n  - F\ncontinued", [*(sentence(letter) for letter in "ABCDE"), sentence("F\ncontinued")]),
        *(
            (f"{sign}A\n{sign}B [2]", [sentence("A"), sentence("B [2]", 2)])
            for sign in (
                "– ", "— ", "-\u00a0", "\\- ", "◦ ", "‣ ", "・", "· ", "→ ", "✅ ", "★", "- ✅ ", "&bull; ", "a) ", "(b) ", "A. ", "(1) ", "ii) ",
                "①", "1、", "（1）", "一、", "1️⃣ ",
            )
        ),
        ("1.北は\n2.南は [2]", [sentence("北は"), sentence("南は [2]", 2)]),
        ("**1. A** leads.\n**2. B** trails [2].", [sentence("**1. A** leads."), sentence("**2. B** trails [2].", 2)]),
        ("**1. A**\n### **2. B**\n## 3 C", [heading("**1. A**"), heading("### **2. B**"), heading("## 3 C")]),
        ("**1. A** leads\n**2. B** trails [2]", [sentence("**1. A** leads"), sentence("**2. B** trails [2]", 2)]),
        ("99. That is it. 1.2. So", [sentence("99. That is it."), sentence("1.2. So")]),
        ("1. A\n2. B\n   1. C\n   2. D\n3. E\n1.1. F\n1.2. G", [sentence(letter) for letter in "ABCDEFG"]),
        # a line that the reader sees ending, and one that names what it is about
        *(
            (f"A leads{end}B trails [2]", [sentence("A leads"), sentence("B trails [2]", 2)])
            for end in ("  \n", "   \r\n", "\\\n", "<br>", "<br />", "<hr>", "</p>")
        ),
        ("A leads \nby far [1]", [sentence("A leads \nby far [1]", 1)]),
        ("| h |  \n|--|  \n| a |  ", [heading("| h |"), row("| a |")]),
        ("**A:** leads\n**B**: trails [2]", [sentence("**A:** leads"), sentence("**B**: trails [2]", 2)]),
        ("-A leads\n–B trails [2]", [sentence("A leads"), sentence("B trails [2]", 2)]),
        ("***A***\n✅ **B**\n**C** ✅\n__D__", [heading("***A***"), heading("**B**"), heading("**C** ✅"), heading("__D__")]),
        ("42. [1]\nB. [2]\n- [3]", [sentence("42. [1]", 1), sentence("B. [2]\n- [3]", 2, 3)]),
        ("A\n1.5 litres\n-5 degrees\n2024. A year", [sentence("A\n1.5 litres\n-5 degrees\n2024."), sentence("A year")]),
        ("A\n```python\nx = 1\n```\nB", [sentence("A"), sentence("x = 1"), sentence("B")]),
        ("~~~\ny\n~~~", [sentence("y")]),
        ("```py [1]\nx", [sentence("[1]\nx", 1)]),
        ("A.\n```py [1]", [sentence("A.\n```py [1]", 1)]),
        ("``` two words\nnext", [sentence("``` two words"), sentence("next")]),
        ("```x = 1``` holds.", [sentence("```x = 1``` holds.")]),
        ("> A leads\n> by far.\n>\n> B.", [sentence("A leads\n> by far."), sentence("B.")]),
        ("> - A\n> > B", [sentence("A\n> > B")]),
        ("> # Title", [heading("# Title")]),
        ("A\n* * *\nB\n>\nC\n___\nD", [sentence(letter) for letter in "ABCD"]),
        ("A\r\nB\rC\u2028\u2028D", [sentence("A\r\nB\rC"), sentence("D")]),
    ],
)  # fmt: skip
def test_the_parts_of_an_answer(text, expected):
    assert units(text) == expected


def test_a_row_is_judged_with_the_facts_in_the_head_of_its_table():
    table = (
        "| Score | North [1] | South [2] |\n|---|---|---|\n| May | 81.4 | 79 |\n| June | 81.4 | 3 |\n| May | 81.4 [2] |"
    )
    assert [(finding["code"], finding["place"]["text"]) for finding in check(table)["findings"]] == [
        ("number_in_other_fact", "3"),
        ("number_in_other_fact", "81.4"),
    ]
    unknown = check("| North [7] |\n|---|\n| 81.4 |")
    assert codes(unknown) == ["citation_unknown"]  # once, for the head


@pytest.mark.parametrize("name", ["points de pourcentage", "points_de_pourcentage", "puntos porcentuales", "рост, п.п.", "п. п.", "Prozentpunkte", "change_pp", "percentage_points"])
def test_a_column_named_for_percentage_points_holds_no_percentages(name):
    assert codes(check("Up 2.4 pp [1].", [{name: "2.4"}])) == []
    assert codes(check("Up 2.4 % [1].", [{name: "2.4"}])) == ["number_unclear"]


@pytest.mark.parametrize("name", ["cost_per_center", "cost per center", "storms_per_century", "super-center", "тел. групп. п."])
def test_a_part_of_another_word_says_nothing_about_a_column(name):
    assert codes(check("Up 2.4 % [1].", [{name: "2.4"}])) == codes(check("Up 2.4 pp [1].", [{name: "2.4"}])) == ["number_unclear"]


@pytest.mark.parametrize("name", ["share_per_cent", "part en pour cent", "por ciento", "доля в процентах", "share_pct"])
def test_a_column_named_for_percentages_holds_no_points(name):
    assert codes(check("It is 2.4 % [1].", [{name: "2.4"}])) == []
    assert codes(check("It is 2.4 pp [1].", [{name: "2.4"}])) == ["number_unclear"]


def test_a_column_that_is_named_as_a_percentage_holds_percentages():
    given = [
        {
            "accuracy_%": "88,2",
            "change pct": -4,
            "Percent done": "12 of 50",
            "percentile": "95",
            "share": "17",
            "n": "3",
        }
    ]
    assert codes(check("88,2 % [1].", given)) == codes(check("88,2 [1].", given)) == []
    assert codes(check("−4 % and -4 [1].", given)) == []
    assert codes(check("88 % [1].", given)) == ["number_rounded"]
    assert codes(check("4 % [1].", given)) == ["number_unclear"]  # another sign
    assert (
        codes(check("12 % [1].", given))
        == codes(check("95 % [1].", given))
        == codes(check("17 % [1].", given))
        == ["number_unclear"]
    )
    assert codes(check("88 percentage points [1].", given)) == ["number_unclear"]
    share = calculation("44.1 %", "a / b", a=(1, "88,2 %"), b=(1, "3"))
    assert "calculation_input_not_found" not in codes(check("x [1].", given, [share]))


def test_only_sentences_and_rows_need_a_citation():
    text = "# Head\n\nLead:\n\nA claim.\n\n| h |\n|---|\n| cell |\n\nAnother [9]."
    result = check(text)
    assert [(item["code"], item["place"]["text"]) for item in result["findings"]] == [
        ("sentence_uncited", "A claim."),
        ("sentence_uncited", "| cell |"),
        ("citation_unknown", "[9]"),
    ]


@pytest.mark.parametrize("text", ["", "  \n\n", "[1]", "[1] [2].", "---", "> \n- \n```\n```", "**", "1) \n"])
def test_an_answer_without_text_is_a_finding(text):
    result = check(text)
    assert codes(result) == ["answer_blank"]
    assert result["findings"][0]["place"] == {"path": "/answer", "start": None, "end": None, "text": None}
    assert (result["outcome"], result["units"], result["numbers"]) == ("problem", [], [])


# ------------------------------------------------------------------------ citations


@pytest.mark.parametrize(
    "written, cites",
    [
        ("[1]", [1]),
        ("[1, 2]", [1, 2]),
        ("[1;2]", [1, 2]),
        ("[1][2]", [1, 2]),
        ("[2] [1] [2]", [2, 1]),
        ("[1-3]", [1, 2, 3]),
        ("[1–3]", [1, 2, 3]),
        ("[3-1]", [1, 2, 3]),
        ("[ 1 ,\u00a03\t]", [1, 3]),
        ("[1-1]", [1]),
        ("[2-9999]", [2, 3, 9999]),
        ("[0-2]", [0, 1, 2]),
        ("[7-9]", [7, 9]),
        ("[9999]", [9999]),
        ("【1】", [1]),
        ("【1, 3】【2】", [1, 3, 2]),
        ("[^1]", [1]),
        ("[^1][^2]", [1, 2]),
        ("[^9]", [9]),
        ("[^1, ^2]", [1, 2]),
        ("［1］", [1]),
        ("【1†source】", [1]),
        ("【2†L4-L9】", [2]),
    ],
)
def test_the_forms_of_a_citation(written, cites):
    result = check(f"They ran {written}.")
    assert [unit["cites"] for unit in result["units"]] == [cites]
    assert result["numbers"] == []  # the digits of a citation are no numbers
    unknown = [number for number in cites if not 1 <= number <= len(FACTS)]
    assert codes(result) == (["citation_unknown"] if unknown else [])
    assert [finding["place"]["text"] for finding in result["findings"]] == ([written] if unknown else [])


@pytest.mark.parametrize("written", ["[1.5]", "[12345]", "[^x]", "[x]", "[1,]", "[]", "[1,\n2]", "(1)", "[1 2]", "【1", "【1]", "[^^1]", "【†1】", "[1†source]"])
def test_what_is_no_citation(written):
    result = check(f"They ran {written}.")
    assert all(unit["cites"] == [] for unit in result["units"])
    assert "sentence_uncited" in codes(result)


# ------------------------------------------------------------------------ numbers


def judged(text, given, calculations=()):
    """Where each number of an answer was found, with the code and the fact of its finding."""
    result = check(text, given, calculations)
    notes = {
        (finding["place"]["start"], finding["place"]["end"]): (finding["code"], finding["seen"])
        for finding in result["findings"]
        if finding["code"].startswith("number_")
    }
    rows = []
    for number in result["numbers"]:
        code, seen = notes.get((number["start"], number["end"]), (None, None))
        rows.append((number["found"], code, seen and seen["fact_number"]))
    return rows


EVIDENCE = ("evidence", None, None)
CALCULATED = ("calculation", "number_from_calculation", None)


def rounded(fact_number):
    return ("rounded", "number_rounded", fact_number)


def unclear(fact_number):
    return ("unclear", "number_unclear", fact_number)


def elsewhere(fact_number):
    return ("other_fact", "number_in_other_fact", fact_number)


COMPUTED = ("maybe_computed", "number_looks_computed", None)
WORD = ("nowhere", "number_may_be_a_word", None)
NOWHERE = ("nowhere", "number_not_found", None)


@pytest.mark.parametrize(
    "text, given, calculations, expected",
    [
        # the same number in a cited fact
        ("It is 2.4 [1].", ["x 2.4"], (), EVIDENCE),
        ("It is 3 [1].", ["three runs"], (), EVIDENCE),
        ("It is 2.4 [1].", ["x 2.4", "y"], [calculation("2.4", "a", a=(1, "2.4"))], EVIDENCE),
        # then a calculation whose inputs are cited
        ("It is 2.4 [1, 2].", FACTS, [GAP], CALCULATED),
        ("It is 2.4 [1-2].", ["81.4 and 2.41", "79"], [GAP], CALCULATED),
        # then a more exact or an open number of a cited fact, the first fact of them
        ("It is 2.4 [1].", ["2.41", "2.4"], (), rounded(1)),
        ("It is 2.4 [3, 2].", ["x", "2.41", "2.44"], (), rounded(2)),
        ("It is 2.4 [1].", ["2.4 %", "2.4"], (), unclear(1)),
        ("It is 2.4 [1, 2].", ["2.4 %", "2.41"], (), rounded(2)),
        # then the number in another fact, or a calculation from another fact
        ("It is 79 [1].", FACTS, (), elsewhere(2)),
        ("It is 79 [1].", ["x", "79", "79"], (), elsewhere(2)),
        ("It is 2.4 [3].", FACTS, [GAP], elsewhere(1)),
        ("It is 2.4 [1].", FACTS, [GAP], elsewhere(2)),
        ("It is 2.4 [3].", [*FACTS[:2], "x", "2.4"], [GAP], elsewhere(4)),
        ("It is 4 [1].", ["GPT-4 ran", "4 users"], (), elsewhere(2)),
        ("It is 2.4 [1].", ["model x2.4 ran", "81.4", "79"], [calculation("2.4", "a - b", a=(2, "81.4"), b=(3, "79"))], elsewhere(2)),
        # then the digits in a name of a cited fact
        ("It is 4 [1].", ["GPT-4 ran", "x"], (), unclear(1)),
        ("It is 7 [1].", ["x7 ran 3 and 4 times"], (), unclear(1)),
        ("It is 7 [2].", ["x7 ran", "3 and 4"], (), COMPUTED),
        # then what two numbers of the cited facts give, a small number that may be a word, or nothing
        ("It is 2.4 [1, 2].", FACTS, (), COMPUTED),
        ("It is 2.4 [1].", FACTS, (), NOWHERE),
        ("It is 7 [1].", ["3 and 4"], (), COMPUTED),
        ("It is 7 [1].", ["30 and 40"], (), WORD),
        ("It is 13 [1].", ["30 and 40"], (), NOWHERE),
        ("It was 4 May 2020 [1].", ["2 May 2020 and 2"], (), NOWHERE),
    ],
)  # fmt: skip
def test_a_number_is_judged_step_by_step(text, given, calculations, expected):
    assert judged(text, given, calculations)[-1] == expected


@pytest.mark.parametrize(
    "text", ["It is 81.4 and 79.", "It is 81.4 and 79 [9].", "# Both: 81.4 and 79", "81.4 and 79:"]
)
def test_without_a_known_citation_all_facts_count(text):
    assert judged(text, FACTS) == [EVIDENCE, EVIDENCE]


@pytest.mark.parametrize("text", ["# Only 79 [1]", "79 against [1]:", "| 79 [1] |"])
def test_a_heading_a_lead_in_and_a_row_are_judged_with_what_they_cite(text):
    assert judged(text, FACTS) == [elsewhere(2)]


@pytest.mark.parametrize(
    "text",
    ["2. 99 [1]\n3. A [1]", "See\nhttps://e.org/a 99) A [1].", "**99.** That is it [1].", "99. That is it [1].", "(99) points [1].", "99) A [1].", "## 99 errors [1]", "**99.** [1]", "99、北 [1]。", "- 99. South follows [1].", "- 99. [1]", "1. 99. North leads [1].", "[1] 99. North leads.", "North leads\n[1] 99. ", "99. [1]", "\n> 99. [1]"],
)  # fmt: skip
def test_a_number_that_a_line_is_about_is_no_marker(text):
    result = check(text)
    assert [(number["text"], number["found"]) for number in result["numbers"]] == [("99", "nowhere")]
    assert "number_not_found" in codes(result)


@pytest.mark.parametrize(
    "name", ["gain_percentage_points", "change_pct_points", "рост, процентных пунктов", "gain (pp)"]
)
def test_a_column_of_percentage_points_holds_no_percentages(name):
    assert codes(check("Up 2.4 percentage points [1].", [{name: "2.4"}])) == []
    assert codes(check("Up 2.4 pp and 2.4 [1].", [{name: "2.4"}])) == []
    assert codes(check("Up 2.4 % [1].", [{name: "2.4"}])) == ["number_unclear"]
    for text, found in (("5 % [1].", ["number_unclear"]), ("5 pp [1].", [])):
        for other in ("change_pct_pts", "change ppt"):
            assert codes(check(text, [{other: "5"}])) == found
    for other in ("checkpoint_accuracy_pct", "share of data points, %", "percent_of_points"):
        assert codes(check("Up 2.4 % [1].", [{other: "2.4"}])) == []
    for other in ("points", "basis_points", "app"):
        assert (
            codes(check("Up 2.4 % [1].", [{other: "2.4"}]))
            == codes(check("Up 2.4 pp [1].", [{other: "2.4"}]))
            == ["number_unclear"]
        )


def test_a_number_written_as_in_the_fact_is_the_same():
    given = ["1.234 Nutzer", "3,5 % und 12.345 Euro"]  # alone, the first reads as 1.234 and not as 1234
    assert codes(check("Es sind 1.234 Nutzer [1] und 3,5 % [2]. Es sind 12.345 Euro [2].", given)) == []
    for written in ("81.4％", "81.4\\%", "81,4 Prozent", "81,4 pour cent"):
        assert codes(check(f"Rate {written} [1].", ["Rate: 81.4%"])) == []


@pytest.mark.parametrize("text", ["2. A [1]", "## 2 A [1]", "**2.** A [1]", "1.1. A [1]", "2.2. A [1]"])
def test_a_number_that_counts_nothing_is_judged(text):
    assert len(check(text)["numbers"]) == 1


@pytest.mark.parametrize(
    "text",
    ["2. A [1]\n3. B [1]", "1.1. A [1]\n1.2. B [1]", "7) A [1]\n\n8) B [1]", "1. A [1]\n   1.1. B [1]", "0. A [1]"],
)
def test_a_count_need_not_start_with_one(text):
    assert check(text)["numbers"] == []


def test_the_whole_answer_shows_how_decimals_are_written():
    assert judged("It is 1,234 [1].", ["1234"]) == [EVIDENCE]
    assert judged("It is 1,234 [1].\n\nThen 0,5 [1].", ["1234 and 0,5"])[0] != EVIDENCE


@pytest.mark.parametrize("between", ["\n", "\n\n", "\r\n", "\r", "\u2028", "\n- ", "\n> ", "\n|", "\n```\n"])
def test_no_date_is_read_across_two_blocks(between):
    result = check(f"# Sales in May{between}5 new deals [1].", ["5 deals"])
    assert [(number["text"], number["kind"], number["found"]) for number in result["numbers"]] == [
        ("5", "number", "evidence")
    ]


def test_a_number_at_the_end_of_a_block_is_read_whole():
    assert [number["text"] for number in check("North scored 81.4\n- South scored 79\n| 3 |")["numbers"]] == [
        "81.4",
        "79",
        "3",
    ]


def test_a_date_is_read_across_the_lines_of_a_paragraph():
    result = check("It was signed on 5\nMay [1].", ["5 May"])
    assert [(number["kind"], number["found"]) for number in result["numbers"]] == [("date", "evidence")]


def test_digits_in_list_markers_heading_labels_and_fence_words_are_no_numbers():
    result = check(
        "> 1. A [1]\n> 2) B [1]\n``` 7\n2.1. C [1]\n**3.** D [1]\n**4. E** [1]\n## 5 Parts [1]\n### 5.1 F [1]"
    )
    assert result["numbers"] == []
    assert result["not_checked"] == ["meaning", "quality_of_sources", "omissions"]


def test_what_headings_say_without_a_citation_is_listed_as_not_checked():
    for text, listed in (
        ("# A", True),
        ("As follows:", True),
        ("# A [1]", False),
        ("A [1].", False),
        ("| h |\n|--|\n| a [1] |", True),
    ):
        assert ("headings" in check(text)["not_checked"]) is listed, text


def test_what_an_answer_says_in_words_and_names_is_listed_as_not_checked():
    result = check("Twenty runs of GPT-4 [1].")
    assert result["not_checked"] == [
        "meaning",
        "quality_of_sources",
        "omissions",
        "numbers_in_words",
        "numbers_in_names",
    ]
    assert result["checked"] == ["citations"]


# ------------------------------------------------------------------------ calculations


@pytest.mark.parametrize(
    "text, given, expected",
    [
        ("Gap 2.4 [1, 2].", GAP, ["number_from_calculation"]),
        ("Gap 2.6 [1, 2].", calculation("2.6", "a - b", a=(1, "81.4"), b=(2, "79")), ["calculation_wrong", "number_not_found"]),
        ("Gap 99 [1, 2].", calculation("99", "a - a + 99", a=(1, "81.4")), ["calculation_not_allowed", "number_not_found"]),
        ("Gap [1, 2].", GAP, ["calculation_not_needed"]),
        ("From 81.4 to 79 [1, 2].", GAP, ["calculation_not_needed"]),
        ("Gap 98 [1, 2].", GAP, ["calculation_unused", "number_not_found"]),
        ("Gap 2.4 [1, 2].", calculation("2.4", "a - b", a=(2, "81.4"), b=(1, "79")), ["calculation_input_not_found", "number_looks_computed"]),
        ("Gap 2.4 [1, 2].", calculation("2.4", "a - b", a=(1, "81.4"), b=(4, "79")), ["calculation_input_not_found", "number_looks_computed"]),
        ("Gap 2.4 [1, 2].", calculation("2.4", "a - b", a=(1, "81.4"), b=(512, "79")), ["calculation_input_not_found", "number_looks_computed"]),
    ],
)  # fmt: skip
def test_a_calculation_is_done_again_with_the_numbers_of_the_facts(text, given, expected):
    result = check(text, FACTS, [given])
    assert codes(result) == expected
    paths = {"/calculations/0" if code.startswith("calculation") else "/answer" for code in expected}
    assert {finding["place"]["path"] for finding in result["findings"]} == paths


def test_a_calculation_may_leave_out_the_sign_of_a_percentage():
    known = ["It rose to 3.6%.", {"before_pct": "3.5"}, "3.5 million or 3.5%"]
    given = calculation("0.1", "a - b", a=(1, "3.6"), b=(2, "3.5"))
    assert codes(check("Up by 0.1 percentage points [1, 2].", known, [given])) == ["number_from_calculation"]
    given = calculation("0.1", "a - b", a=(1, "3.6"), b=(3, "3.5"))
    assert "calculation_input_not_found" in codes(check("Up by 0.1 percentage points [1, 3].", known, [given]))
    named = [{"now_pct": "3.6", "count": 7}, {"before_pct": "3.5"}, {"count": "3.6"}, {"before": "3.5"}]
    given = calculation("0.1", "a - b", a=(1, "3.6"), b=(2, "3.5"))
    assert codes(check("Up by 0.1 percentage points [1, 2].", named, [given])) == ["number_from_calculation"]
    given = calculation("0.1", "a - b", a=(3, "3.6"), b=(4, "3.5"))
    assert codes(check("Up by 0.1 percentage points [3, 4].", named, [given])) == ["number_unclear"]


def test_a_result_of_another_kind_is_a_doubt_even_where_the_fact_has_the_number():
    known = ["The rate rose from 29.8% to 33.2%. Exports grew by 3.4%."]
    given = calculation("3.4 percentage points", "a - b", a=(1, "33.2%"), b=(1, "29.8%"))
    assert codes(check("The rate rose by 3.4% [1].", known, [given])) == ["number_unclear"]
    assert codes(check("The rate rose by 3.4 percentage points [1].", known, [given])) == ["number_from_calculation"]


def test_a_result_with_the_other_sign_or_without_the_scale_of_a_table_is_a_doubt():
    given = ["Output was 120 in 2024 and 90 in 2025.", {"north_musd": "4.91", "south_musd": "2.31"}]

    def said(text, result, expression, **inputs):
        return codes(check(text, given, [calculation(result, expression, **inputs)]))

    assert said("Output fell by 25% [1].", "25%", "(new - old) / old * 100", new=(1, "90"), old=(1, "120")) == ["number_unclear"]
    assert said("Output fell by 25% [1].", "25%", "(old - new) / old * 100", new=(1, "90"), old=(1, "120")) == ["number_from_calculation"]
    assert said("Together they had $7.2 million [2].", "$7.2 million", "a + b", a=(2, "4.91"), b=(2, "2.31")) == ["number_unclear"]
    assert said("Together they had $7.3 million [2].", "$7.3 million", "a + b", a=(2, "4.91"), b=(2, "2.31"))[0] == "calculation_wrong"
    # A fact that the sentence cites has the number, but the calculation from another one speaks against it.
    given = [{"users": "3 million"}, {"arm a": "1", "arm b": "2"}, "Sales rose by 25% to 3.04 million.", "Sales were 100 in 2019, then 75."]
    assert said("There are 3 million users [1].", "3 million", "a + b", a=(2, "1"), b=(2, "2")) == ["number_unclear"]
    assert said("There are 3 million of them [3].", "3 million", "a + b", a=(2, "1"), b=(2, "2")) == ["number_unclear"]
    for result in ("25%", "-25%"):
        assert said("Sales rose by 25% [3].", result, "(new - old) / old * 100", new=(4, "75"), old=(4, "100")) == ["number_unclear"]
    assert said("Sales rose by 25% [3].", "25%", "(old - new) / old * 100", new=(4, "75"), old=(4, "100")) == []
    given = ["Arm A: 100. Arm B: 75.", "In all 75 of them, and 100 before."]
    right, turned = calculation("25", "a - b", a=(1, "100"), b=(1, "75")), calculation("25", "a - b", a=(2, "75"), b=(2, "100"))
    for calculations in ([right, turned], [turned, right]):
        for cited in ("[1]", "[1, 2]"):
            assert codes(check(f"It changed by 25 {cited}.", given, calculations)) == ["calculation_wrong", "number_from_calculation"], cited
    # Inputs without their signs are a doubt only where the sentence cites them.
    given, sum_of_losses = ["It fell by 3.", {"a": "-1", "b": "-2"}], calculation("3", "a + b", a=(2, "1"), b=(2, "2"))
    assert codes(check("It fell by 3 [1].", given, [sum_of_losses])) == []
    assert codes(check("It fell by 3 [1, 2].", given, [sum_of_losses])) == ["number_unclear"]
    given = ["Output was 120 in 2024 and 90 in 2025.", {"north_musd": "4.91", "south_musd": "2.31"}]
    # What may follow from a fact that the sentence does not cite is no result of it.
    assert said("Output fell by 25% [2].", "25%", "(new - old) / old * 100", new=(1, "90"), old=(1, "120")) == ["number_not_found"]


def test_what_fits_only_by_an_open_reading_of_a_fact_is_unclear():
    given = calculation("2750", "a + b", a=(1, "1.250"), b=(2, "1.500"))
    arms = ["Arm A got 1.250 mg.", "Arm B got 1.500 mg."]
    for more, expected in ([], "number_unclear"), (["Placebo: 0.5 mg."], "number_unclear"), (["Placebo: 0,5 mg."], "number_from_calculation"):
        found = check("Together 2750 mg [1, 2].", arms + more, [given])
        assert codes(found) == [expected], more
    assert codes(check("Together 2750 mg [3].", [*arms, "Placebo: 0.5 mg."], [given])) == ["number_not_found"]
    assert codes(check("Together 2750 mg [3].", [*arms, "Placebo: 0,5 mg."], [given])) == ["number_in_other_fact"]
    given = calculation("2.550", "a + b", a=(1, "1250"), b=(1, "1300"))
    assert codes(check("Zusammen 2.550 [1].", ["Es waren 1250 und 1300, je 0,5.", "It was 0.5."], [given])) == ["number_from_calculation"]
    given = calculation("2750", "a + b", a=(1, "1.250"), b=(1, "1.500"))
    assert "calculation_wrong" in codes(check("Together 2750 mg [1].", ["1.250 mg, 1.500 mg and 0.5 mg"], [given]))


def test_the_order_of_the_inputs_does_not_decide_which_fault_is_reported():
    faults = {"a": {"fact_number": 9, "number": "1"}, "b": {"fact_number": 1, "number": "about"}}
    for inputs in (faults, dict(reversed(faults.items()))):
        given = {"result": "1", "expression": "a + b", "inputs": inputs}
        assert codes(check("x [1]", FACTS, [given])) == ["calculation_input_not_found"]


def test_findings_come_in_the_order_of_calculations_and_then_of_units():
    text = "Gone 980 [9]. More 970.\n\nAnd [8] 960."
    result = check(text, FACTS, [GAP, calculation("5", "a", a=(3, "3"))])
    assert [(item["code"], item["place"]["path"], item["place"]["text"]) for item in result["findings"]] == [
        ("calculation_unused", "/calculations/0", None),
        ("calculation_wrong", "/calculations/1", None),
        ("citation_unknown", "/answer", "[9]"),
        ("number_not_found", "/answer", "980"),
        ("sentence_uncited", "/answer", "More 970."),
        ("number_not_found", "/answer", "970"),
        ("citation_unknown", "/answer", "[8]"),
        ("number_not_found", "/answer", "960"),
    ]


def test_every_finding_of_an_answer_is_reached():
    answers = [
        check(""),
        check("No citation. A [9] claim. It is 79 [1]. It is 81 [1]. It is 81.4 % [1]."),
        check("It is 7 [1]. It is 2.4 [1, 2]. It is 500 [1].", FACTS),
        check("It is 2.4 [1, 2].", FACTS, [GAP]),
        check("x [1]", FACTS, [GAP]),
        check("98 [1]", FACTS, [GAP]),
        check("x [1]", FACTS, [calculation("9", "a", a=(1, "81.4"))]),
        check("x [1]", FACTS, [calculation("9", "a", a=(1, "9"))]),
        check("x [1]", FACTS, [calculation("9", "a / a", a=(1, "81.4"))]),
    ]
    reached = {code for result in answers for code in codes(result)}
    never = {code for code in CORE.FINDINGS if code.startswith(("quote_", "comparison_"))}
    never |= {"claim_blank", "evidence_missing", "source_unknown", "location_not_found", "location_not_in_given_part"}
    never |= {"number_only_in_source", "number_not_in_given_part"}  # a fact is whole and is its own source
    assert reached == set(CORE.FINDINGS) - never
    for name in ("answer_blank", "sentence_uncited", "citation_unknown", "number_in_other_fact"):
        assert CORE.FINDINGS[name]["level"] == "problem" and CORE.FINDINGS[name]["next_step"] == "fix_claim"


# ------------------------------------------------------------------------ requests

LONG = LIMITS["fact_characters"]


def numbering(given):
    return ("number_facts", request("number_facts", given))


def said(text, given=None, calculations=()):
    given = facts("x") if given is None else given
    return ("check_answer", request("check_answer", given, answer=text, calculations=list(calculations)))


def refusal_of(operation, given):
    result = asked(operation, given)
    refused = result["refusal"]
    if refused is not None:
        own = {"facts": [], "prompt_text": ""} if operation == "number_facts" else {
            "outcome": "refused", "facts": [], "findings": [], "units": [], "numbers": [], "checked": [], "not_checked": [],
        }  # fmt: skip
        assert result == {**result, **own, "request_sha256": None}
    return refused and (refused["code"], refused["path"], refused["limit"])


def valued(values):
    return numbering([{"id": "a", "values": values}])


def full_lines(last):
    """Facts whose lines hold exactly the limit of bytes, and ``last`` more."""
    given = ["é" * LONG] * 63 + ["é" * 4000, "x" * LONG]
    return facts(*given, "x" * (LIMITS["fact_bytes"] - sum(len(text.encode()) for text in given) + last))


REFUSED = [
    (("number_facts", None), ("field_type", "", None)),
    (("number_facts", {}), ("field_missing", "/schema_version", None)),
    (("number_facts", {**numbering(facts("x"))[1], "more": 1}), ("field_unknown", "/more", None)),
    (("number_facts", {**numbering(facts("x"))[1], "schema_version": "v0"}), ("value_not_allowed", "/schema_version", None)),
    (("check_answer", numbering(facts("x"))[1]), ("value_not_allowed", "/schema_version", None)),
    (("check_answer", {key: value for key, value in said("x")[1].items() if key != "answer"}), ("field_missing", "/answer", None)),
    (numbering(facts("x") * 2), ("id_repeated", "/facts/1/id", None)),
    (numbering([fact(str(number), "x") for number in range(513)]), ("too_many", "/facts", 512)),
    (numbering([{"id": "a"}]), ("field_missing", "/facts/0/text", None)),
    (numbering([{"id": "a", "text": "x", "values": {"a": 1}}]), ("field_unknown", "/facts/0/values", None)),
    (numbering([{"id": "", "text": "x"}]), ("too_short", "/facts/0/id", 1)),
    (numbering([{"id": "a" * 257, "text": "x"}]), ("too_long", "/facts/0/id", 256)),
    (valued({"a": 1.5}), ("field_type", "/facts/0/values/a", None)),
    (valued({"a": [1]}), ("field_type", "/facts/0/values/a", None)),
    (valued({"a": 1 << 53}), ("out_of_range", "/facts/0/values/a", (1 << 53) - 1)),
    (valued({"a": -(1 << 53)}), ("out_of_range", "/facts/0/values/a", 1 - (1 << 53))),
    (valued({}), ("too_few", "/facts/0/values", 1)),
    (valued({str(number): 1 for number in range(65)}), ("too_many", "/facts/0/values", 64)),
    (valued({"": 1}), ("name_not_allowed", "/facts/0/values", 1)),
    (valued({"a" * 257: 1}), ("name_not_allowed", "/facts/0/values", 256)),
    (valued({"a": "x" * (LONG + 1)}), ("too_long", "/facts/0/values/a", LONG)),
    (valued({"a": "x" * (LONG - 2)}), ("too_long", "/facts/0", LONG)),
    (numbering(facts("x" * (LONG + 1))), ("too_long", "/facts/0/text", LONG)),
    (numbering(facts("x", "")), ("too_short", "/facts/1", 1)),
    (numbering(facts("x", " \n ")), ("too_short", "/facts/1", 1)),
    (numbering(facts("--- | ***")), ("too_short", "/facts/0", 1)),
    (numbering(facts("\ud800")), ("text_not_unicode", "/facts/0/text", None)),
    (numbering(full_lines(1)), ("too_much_text", "/facts", LIMITS["fact_bytes"])),
    (said("x" * (LIMITS["answer_characters"] + 1)), ("too_long", "/answer", LIMITS["answer_characters"])),
    (said("x", calculations=[calculation("1", "a", a=(1, "1"))] * 65), ("too_many", "/calculations", 64)),
    (said("x", calculations=[calculation("1", "a", a=(0, "1"))]), ("out_of_range", "/calculations/0/inputs/a/fact_number", 1)),
    (said("x", calculations=[calculation("1", "a", a=(513, "1"))]), ("out_of_range", "/calculations/0/inputs/a/fact_number", 512)),
    (said("a\n\n" * 2049), ("too_many_units", "/answer", 2048)),
    (said("a [1-512]\n" * 33, [fact(str(number), "x") for number in range(512)]), ("too_many_citations", "/answer", 16384)),
    (said("a " + "[1]" * 16385), ("too_many_citations", "/answer", 16384)),
    (said("1 2 " * 257), ("too_many_numbers", "/answer", 512)),
]  # fmt: skip


@pytest.mark.parametrize("given, expected", REFUSED)
def test_a_request_of_the_wrong_form_or_over_a_limit_is_refused_by_name(given, expected):
    assert refusal_of(*given) == expected


def test_every_refusal_of_these_requests_is_reached():
    reached = {expected[0] for _, expected in REFUSED}
    assert reached == set(CORE.REFUSALS) - {"id_unknown", "too_much_search", "too_many_quotes"}


@pytest.mark.parametrize(
    "given",
    [
        numbering([fact(str(number), "x") for number in range(512)]),
        numbering([]),
        numbering(full_lines(0)),
        said("x", [fact("a", "x" * LONG)]),
        numbering(facts("x" * LONG)),
        valued({"a": "x" * (LONG - 3)}),
        valued({"a" * 256: (1 << 53) - 1}),
        valued({str(number): 1 - (1 << 53) for number in range(64)}),
        said("x" * LIMITS["answer_characters"]),
        said("x", calculations=[calculation("1", "a", a=(1, "1"))] * 64),
        said("a\n\n" * 2048),
        said("a " + "[1]" * 16384),
        said("1 2 " * 128),
        said("x [1]", []),
    ],
)
def test_a_request_at_a_limit_is_answered(given):
    assert refusal_of(*given) is None


VALUES = [None, 1, -1, 1.5, True, "", " ", [], {}, 10**30, "\ud800", [None], {"": 1}, "9" * 9000, "\x00", float("nan")]
PIECES = [
    "word", "North", "а", "数", "5", "12.5", "81.4", "3", "2024", "May ", " ", " ", " ", "\t", "\u00a0", "\n", "\n", "\n\n",
    "\r\n", "\u2028", ". ", ".", "!", "?", "。", ":", "：", ",", "[1]", "[2, 3]", "[1-9]", "[9]", "[0]", "[1–2]", "[", "]",
    "[^1]", "【2】", "[1.5]", "- ", "* ", "+ ", "• ", "1. ", "1) ", "1.2. ", "# ", "## ", "> ", "|", "| ", "|---|", "--- | ---", "**",
    "__", "*", "_", "```", "```py", "~~~", "===", "---", "e.g.", '"', ")", "`", "– ", "✅ ", "a) ", "(1) ", "B. ", "“", "»",
]  # fmt: skip


def noise(choose, most):
    return "".join(choose.choice(PIECES) for _ in range(choose.randrange(most)))


# Written again here, so that the invariants do not rest on the code they check.
NAMED_NUMBERS = r"[ \t\xa0]*\^?\d{1,4}(?:[ \t\xa0]*[,;\-–][ \t\xa0]*\^?\d{1,4})*[ \t\xa0]*"
CITATION = re.compile(rf"\[{NAMED_NUMBERS}\]|【{NAMED_NUMBERS}】")
IN_FRONT = re.compile(
    r"[\s>]*(?:(?:\(?(?:\d{1,3}(?:\.\d{1,3})*|[A-Za-z])\)|\d{1,3}(?:\.\d{1,3})*\.|[A-Za-z]\.|[-*+–])\s+|•\s*|\d{1,3}[.)](?=数))?"
    r"(?:✅\s*)*"
    r"(?:#{1,6}\s+(?:\*\*|__)?\d{1,3}(?:\.\d{1,3})*(?=\s)|(?:#{1,6}\s+(?:\*\*|__)?|\*\*|__)\d{1,3}(?:\.\d{1,3})*[.)](?=\s|\*\*|__))?"
)


def citations_of(answer):
    """The places of the citations. In code there is one only where nothing else is."""
    code = [
        (m.start(), m.end())
        for m in re.finditer(r"`[^`\n\r\u2028]+`", answer)
        if CITATION.sub("", m.group()).strip("` \t\xa0")
    ]
    found = [m.span() for m in CITATION.finditer(answer) if not any(a < m.start() < b for a, b in code)]
    return [
        (a, b)
        for a, b in found
        if not (answer[b : b + 1] == "(" and re.search(r"(?:^|[^\w*~`\"'”’»“‘«)\]」』”）])!\Z", answer[:a]))
    ]


def no_text(answer):
    """The places of list markers, of labels, and of the lines of code fences that hold one word at most.

    A number in front of a line is 1 or lower, or next to another number of the answer, or it has no place here.
    """
    places, at = set(), 0
    for row_of_text in answer.splitlines(keepends=True):
        front = IN_FRONT.match(row_of_text).end()
        count = re.search(r"(\d+)\D*\Z", row_of_text[:front])
        counts = (
            count is None
            or int(count[1]) <= 1
            or {str(int(count[1]) - 1), str(int(count[1]) + 1)} & set(re.findall(r"\d+", answer))
        )
        rest = row_of_text[front:].strip()
        inside = rest.lstrip("`~")
        fence = rest.startswith(("```", "~~~")) and not set(inside) & set("`~")
        run = rf"(?:{CITATION.pattern})(?:[ \t\xa0]*[,;+–-]?[ \t\xa0]*(?:{CITATION.pattern}))*"
        fence = fence and len(re.sub(rf"\[\s*{run}\s*\]|{run}", " ", inside).split()) <= 1
        places.update(range(at, at + (len(row_of_text) if fence else front)))
        places -= set() if counts else set(range(at + count.start(1), at + count.end(1)))
        at += len(row_of_text)
    return places


def named(citation, facts_there):
    """The numbers a citation names: the ends of its ranges and the facts between them."""
    numbers = []
    for item in re.split("[,;]", citation[1:-1].replace("^", "")):
        ends = [int(end) for end in re.split("[-–]", item)]
        low, high = min(ends), max(ends)
        numbers += [low, *[n for n in range(1, facts_there + 1) if low < n < high], *([high] if high > low else [])]
    return numbers


TURNS = 4000


def test_every_letter_and_citation_of_an_answer_has_its_place():
    choose = random.Random(3)  # noqa: S311
    seen_units = seen_citations = 0
    for _ in range(TURNS):
        answer = noise(choose, 40)
        count = choose.randrange(4)
        result = check(answer, FACTS[:count])
        spans = [(unit["start"], unit["end"]) for unit in result["units"]]
        assert all(0 <= start < end <= len(answer) for start, end in spans), answer
        assert all(before[1] <= after[0] for before, after in zip(spans, spans[1:], strict=False)), answer
        citations = citations_of(answer)
        cited = {place for start, end in citations for place in range(start, end)}
        inside = {place for start, end in spans for place in range(start, end)}
        excused = cited | no_text(answer)
        assert all(place in inside or place in excused for place, sign in enumerate(answer) if sign.isalnum()), answer
        if spans:
            seen_citations += len(citations)
            for start, end in citations:
                assert sum(first <= start and end <= last for first, last in spans) == 1, answer
        else:
            assert "answer_blank" in codes(result), answer
        in_head = []  # what the heading in front of some rows cites
        for unit, (start, end) in zip(result["units"], spans, strict=True):
            mine = [named(answer[a:b], count) for a, b in citations if start <= a and b <= end]
            mine = list(dict.fromkeys(number for numbers in mine for number in numbers))
            assert unit["cites"] == mine or (unit["kind"] == "row" and not mine and unit["cites"] == in_head), answer
            in_head = mine if unit["kind"] == "heading" else in_head if unit["kind"] == "row" else []
        for finding in result["findings"]:
            place = finding["place"]
            assert place["text"] is None or answer[place["start"] : place["end"]] == place["text"], answer
        read = set()
        for number in result["numbers"]:
            assert answer[number["start"] : number["end"]] == number["text"], answer
            read |= set(range(number["start"], number["end"]))
        # No digit is passed over without a word.
        passed_over = [place for place, sign in enumerate(answer) if sign.isdigit() and place not in read | excused]
        assert not passed_over or "numbers_in_names" in result["not_checked"], answer
        # An empty line in front of an answer moves its places and changes nothing else.
        moved = check("\n\n" + answer, FACTS[:count])
        assert [(u["kind"], u["start"] - 2, u["cites"]) for u in moved["units"]] == [
            (u["kind"], u["start"], u["cites"]) for u in result["units"]
        ], answer
        assert [(n["start"] - 2, n["found"]) for n in moved["numbers"]] == [
            (n["start"], n["found"]) for n in result["numbers"]
        ], answer
        assert codes(moved) == codes(result), answer
        seen_units += len(spans)
    assert seen_units > 4000 and seen_citations > 1000


MARKUP = [
    "<br>",
    "<li>",
    "</li>",
    "<p>",
    "<b>",
    "</b>",
    "<!--",
    "-->",
    "\\",
    "&nbsp;",
    "&bull;",
    "<",
    ">",
    "(https://e.org/1)",
    "![1]",
    "<sub>",
]


def test_html_and_escapes_change_no_place():
    choose = random.Random(9)  # noqa: S311
    for _ in range(3000):
        answer = "".join(
            choose.choice(PIECES if choose.random() < 0.6 else MARKUP) for _ in range(choose.randrange(30))
        )
        result = check(answer)
        spans = [(unit["start"], unit["end"]) for unit in result["units"]]
        assert all(0 <= start < end <= len(answer) for start, end in spans), answer
        assert all(before[1] <= after[0] for before, after in zip(spans, spans[1:], strict=False)), answer
        for item in [*result["numbers"], *(finding["place"] for finding in result["findings"])]:
            assert item["text"] is None or answer[item["start"] : item["end"]] == item["text"], answer


def test_no_request_raises():
    choose = random.Random(5)  # noqa: S311

    def damaged(value):
        if choose.random() < 0.02:
            return choose.choice(VALUES)
        if isinstance(value, dict):
            return {
                (choose.choice(["\ud800", "", "x" * 300, "a~/b"]) if choose.random() < 0.01 else key): damaged(item)
                for key, item in value.items()
            }
        return [damaged(item) for item in value] if isinstance(value, list) else value

    answered = 0
    for _ in range(3000):
        given = [noise(choose, 12) + " x", {"a b": choose.choice([None, True, -3, noise(choose, 6)])}]
        given = facts(*given[: choose.randrange(3)])
        expression = choose.choice(["a - b", "a / b * 100", "a", "1", "a -", "a / b"])
        sums = [calculation(choose.choice(PIECES), expression, a=(choose.randrange(1, 4), choose.choice(PIECES)))]
        operation = choose.choice(["number_facts", "check_answer"])
        fields = {} if operation == "number_facts" else {"answer": noise(choose, 30), "calculations": sums}
        result = getattr(A, operation)(damaged(request(operation, given, **fields)))
        assert A._core_requests.shape_refusal(result, A.schemas()[operation]["result"]) is None
        json.dumps(result, ensure_ascii=False).encode()
        answered += result["refusal"] is None
    assert answered > 1000


def test_the_same_request_gives_the_same_bytes_in_another_process():
    given = [NORTH, SOUTH, "1 200 a, 1.2 thousand b, 12,5 and 12.49, 1,2 тыс, 12 %, 1.234 on 3 May and 3.5.2026"]
    text = (
        "- North: 2.4 ahead [1-3]. 12 [2] and 1200 and 0.12 and 3 May 2026 [3].\n| x | 5 |\n|---|---|\n| 7 | 81 [9] |"
    )
    asked_for = {
        "number_facts": request("number_facts", facts(*given)),
        "check_answer": answering(text, given, [GAP, calculation("7", "a", a=(3, "12"))]),
    }
    code = (
        "import json, sys, _core_answers; "
        "sys.stdout.write(json.dumps([getattr(_core_answers, name)(given) for name, given in json.load(sys.stdin).items()]))"
    )
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            input=json.dumps(asked_for), capture_output=True, text=True, check=True, timeout=120,
            env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(SCRIPTS)},
        ).stdout
        for seed in ("0", "1", "2")
    }  # fmt: skip
    assert outputs == {json.dumps([asked(name, item) for name, item in asked_for.items()])}


# ------------------------------------------------------------------------ time

AWKWARD = [
    "[", "|", "*", "_", "[1]", ". ", "1. ", "1) ", "\n", "- ", " ", "[1,1,1", "[1", "> ", "# ", "a. ", "1 ", "1,", "a\n",
    "- a\n", "| a\n|-\n", "**", "**a", "```", "a\n===\n", "[ ", ".**", ".)", "- [1]\n", "1 May 2020 ", "\u2028",
    "<", "<b ", "<b>", "<li>", "<!--", "<!---->", "`", "`a`a", "`[1]`", "\\", "&bull;", "[1](a", "[[1]", "✅", "✅a\n", "**✅", "(1) ",
    "**1. ", ".“ a ", ". »", "...] a ", "。」", "。と", "zum 1. ", "1. und ", "a.b.", "p.m. ", "![1", "・", "\ufe0f", "—\n",
]  # fmt: skip


def timed(given):
    started = time.process_time()
    result = asked("check_answer", given)
    assert time.process_time() - started < 20
    return result


@pytest.mark.parametrize("piece", AWKWARD)
def test_an_awkward_answer_takes_linear_time(piece):
    most = LIMITS["answer_characters"]
    timed(answering((piece * most)[:most]))


@pytest.mark.parametrize(
    "answer",
    [
        "x! " + " " * 30_000 + "a. " * 11_000,
        "x! " + "[1]" * 10_000 + " a." * 11_000,
        "a [" + "1-512," * 10_000 + "1]",
        "**" + "a*" * 30_000,
        "a|b\n|-|\n" + "|" * 60_000,
    ],
    ids=["blanks and points", "citations and points", "a long citation", "stars", "bars"],
)
def test_long_runs_in_an_answer_take_linear_time(answer):
    timed(answering(answer))


def filled(number):
    return " ".join(f"item {number} scored {number * 1000 + place}.{place % 10} of x{place}," for place in range(200))


MOST = LIMITS["answer_numbers"]
LARGEST = {
    "uncited sentences": " ".join(f"It is {900_000 + place}." for place in range(MOST)),
    "many units": " ".join(f"It is {place} %." for place in range(13, 13 + MOST)) + " Yes." * (2040 - MOST),
    "many scopes": " ".join(f"It is {900_000 + place} [{place % 512 + 1}]." for place in range(MOST)),
    "wide scopes": " ".join(f"It is {900_000 + place} [{place % 450 + 1}-{place % 450 + 31}]." for place in range(MOST)),
    "digits in names": " ".join(f"It is {place}." for place in range(100, 100 + MOST)),
}


@pytest.mark.parametrize("name", list(LARGEST))
def test_the_largest_request_takes_a_few_seconds(name):
    given = [filled(number)[:2040] for number in range(512)]
    result = timed(answering(LARGEST[name], given))
    assert (result["refusal"], len(result["numbers"])) == (None, MOST)


def test_differences_of_times_are_looked_up_and_not_compared_one_by_one():
    given = [
        " ".join(f"{place % 11 + 1}:{(place * 7 + fact) % 60:02}:{(place * 13 + fact * 3) % 60:02}" for place in range(24))
        for fact in range(256)
    ]
    answer = " ".join(f"It took {900_000 + place}.5 seconds." for place in range(128))
    assert len(timed(answering(answer, given))["numbers"]) == 128
    assert codes(check("Lind won by 0.55 seconds [1].", ["Lind won in 1:58.42, ahead of Roth (1:58.97)."])) == ["number_unclear"]


def test_a_number_that_a_fact_has_in_a_way_that_is_not_read_is_a_doubt():
    for answer, fact, expected in (
        ("There were 200 [1].", "There were two hundred left.", ["number_may_be_a_word"]),
        ("There were 200 [1].", "There were 24 left.", ["number_not_found"]),
        ("It grew in 2020-24 [1].", "It grew in 2020–2024.", []),
        ("It grew in 2021 [1].", "It grew in 2020/21.", ["number_unclear"]),
        ("It earned $1.2 million [1].", "Revenue: 1,234", ["number_unclear"]),
        ("It earned 3 million [1].", "Es waren 3 Millionen Euro.", []),
    ):
        assert codes(check(answer, [fact])) == expected, answer


def test_a_cited_fact_may_say_the_number_in_another_form():
    for answer, fact, expected in (
        ("25% of them left [1].", "One in four of them left.", ["number_may_be_a_word"]),
        ("20% of them left [1].", "One in four of them left.", ["number_not_found"]),
        ("It took 24 hours [1].", "It took a day in all.", ["number_may_be_a_word"]),
        ("It is 25.4 cm long [1].", "It is 10 inches long.", ["number_unclear"]),
        ("It is 27 cm long [1].", "It is 10 inches long.", ["number_not_found"]),
        ("It dates from the 19th century [1].", "It was built in 1876 by hand.", ["number_rounded"]),
        ("It dates from the early 19th century [1].", "It was built in 1876 by hand.", ["number_not_found"]),
        ("It dates from the 19th century [1].", "It dates from the XIX century.", []),
        ("300 of them left [1].", "Half of the 600 left.", ["number_looks_computed"]),
        ("Sales were $412,300,000 [1].", "Sales ($m) | 412.3", ["number_unclear"]),
    ):
        assert codes(check(answer, [fact])) == expected, answer


def test_another_cited_fact_with_another_year_leaves_a_doubt():
    given = ["The church was restored in 1876.", "The church was built in 1750.", "It is a fine church."]
    assert codes(check("It was built in the 19th century [1][3].", given)) == ["number_rounded"]
    assert codes(check("It was built in the 19th century [1][2].", given)) == ["number_unclear"]


def test_only_the_cited_facts_are_asked_what_they_say_in_words():
    given = ["North has 40 of them.", "One in four of them left."]
    assert codes(check("25% of them left [2].", given)) == ["number_may_be_a_word"]
    assert "number_may_be_a_word" not in codes(check("25% of them left [1].", given))
    # Two facts are added up only if both are cited.
    given = ["North has 1,204 of them.", "South has 2,307 of them.", "West has 3,110 of them."]
    assert codes(check("Together they have 6,621 [1][2][3].", given)) == ["number_looks_computed"]
    assert codes(check("Together they have 6,621 [1][2].", given)) == ["number_not_found"]


def test_an_amount_in_a_dictionary_of_values_is_read_like_a_text():
    assert codes(check("It is 25.4 cm long [1].", [{"length": "10 inches"}])) == ["number_unclear"]
    assert codes(check("It dates from the 19th century [1].", [{"built": 1876}])) == ["number_rounded"]
