"""A quote that is cut inside a number or a word does not verify, wherever an answer has to verify."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pytest
import yaml

from tests import _labelled_pairs as labelled
from tests._publication_fixture import write_ship_ready_vendor_fixture
from tests._script_loader import load_isolated_module, load_script
from tests.test_grounding_write_path import QUOTE_SOURCE, SLUG, GroundingWriteFixture
from tests.test_publication_readiness import PublicationReadinessTests
from tests.test_strict_evidence import CORE, QUESTION, USAGE, review, save_claims
from tests.test_strict_evidence import host as host

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
VERIFY = load_script("cut_quotes_verify", "verify_quotes.py")
EXPORT = load_script("cut_quotes_export", "export_answers.py")
READINESS = load_isolated_module("cut_quotes_readiness", SCRIPTS / "publication_readiness.py")

RISE = "The mean rose by 2.4 degrees in May."
CUT = "4 degrees in May"
NUMBER_MESSAGE, NUMBER_REMEDIATION = VERIFY._QUOTE_CUT_ADVICE["number"]


class Records:
    """A workspace that holds normalized records, for the check of one entry."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "wiki" / "questions").mkdir(parents=True)
        (root / "sources" / "normalized").mkdir(parents=True)
        (root / "research.yml").write_text("project:\n  name: Cut Quotes\n", encoding="utf-8")
        self.config = VERIFY.load_config(root)

    def record(self, body: str, *, name: str = "a", title: str = "A record", **frontmatter) -> None:
        metadata = {"type": "normalized_source", "source_id": f"web:{name}", "title": title, **frontmatter}
        path, _label = VERIFY.normalized_record_path(self.root, self.config, f"web:{name}")
        path.write_text("---\n" + yaml.safe_dump(metadata, sort_keys=False) + f"---\n{body}", encoding="utf-8")

    def check(self, quote: str, hint: str | None = None, *, name: str = "a", cache=None, claim: str = "A claim.") -> dict:
        entry = {"claim": claim, "source_id": f"web:{name}", "quote": quote, "form": "quote"}
        if hint is not None:
            entry["location_hint"] = hint
        return VERIFY.verify_entry(self.root, self.config, entry, cache)


@pytest.fixture
def records(tmp_path):
    return Records(tmp_path / "workspace")


@pytest.mark.parametrize(("body", "quote", "cut"), [
    (RISE, CUT, "number"),
    ("It fell to -2.4 degrees at night.", "2.4 degrees at night", "number"),
    ("The firm earned 2.4 million in May.", "The firm earned 2.4", "number"),
    ("The drug was ineffective in mice.", "effective in mice", "word"),
    # Found by case and blanks only, and cut there as well.
    ("The drug was INEFFECTIVE in mice.", "effective in mice", "word"),
])
def test_a_cut_quote_does_not_verify_and_says_what_it_cuts(records, body, quote, cut):
    records.record(body)

    result = records.check(quote)

    assert (result["result"], result["cut"]) == ("quote_cut", cut)
    assert (result["message"], result["remediation"]) == VERIFY._QUOTE_CUT_ADVICE[cut]
    # The words about the fault hold no text of the source.
    assert quote not in result["message"] + result["remediation"]
    assert "degrees" not in result["message"] + result["remediation"]


@pytest.mark.parametrize(("body", "quote"), [
    (RISE, "2.4 degrees in May"),
    (RISE, RISE),
    ("The drug was ineffective in mice.", "was ineffective in mice"),
])
def test_a_whole_quote_verifies_as_before(records, body, quote):
    records.record(body)

    result = records.check(quote)

    assert result["result"] == "verified"
    assert "cut" not in result


# Where a text has the number of a note, the sign of a range or a decimal point, as web pages and PDFs leave them.
NOTES_AND_SIGNS = [
    ("We found a decline in insects12 in all regions.", "a decline in insects", None),
    ("Numbers were lower in cities1,2.", "lower in cities", None),
    ("Fewer насекомых12 were seen.", "Fewer насекомых", None),
    ("The area has declined since 2019.13 However, more is known.", "declined since 2019.", None),
    ("The area has declined since 2019.13 However, more is known.", "declined since 2019", None),
    ("Models give a warming of 5°–10°C by then.", "10°C by then", None),
    ('In all "5"-10 people came.', "10 people", None),
    ("In all **5**–10 people came.", "10 people", None),
    ("More is known (see Table 2).15 patients died.", "15 patients died", None),
    ("It rose by 5%.15 patients died.", "15 patients died", None),
    # A short name, a unit with a power, an amount and an opening mark are cut as before.
    ("The CO2 level rose.", "The CO", "word"),
    ("Low vitamin B12 levels.", "Low vitamin B", "word"),
    ("An area of 3 metres2 was used.", "An area of 3 metres", "word"),
    ("It costs 1999.95 euros in all.", "It costs 1999", "number"),
    ("It costs $2019.13 in all.", "It costs $2019", "number"),
    ("Output reached 1850.5 Million tonnes.", "Output reached 1850", "number"),
    ("It costs 1999.95 EUR in all.", "It costs 1999", "number"),
    ('He wrote "-5 degrees" down.', "5 degrees", "number"),
    ("It rose by 2000 millones de euros.", "It rose by 2000", "number"),
    # What did not show before.
    ("The rate rose .5 percent in May.", "5 percent in May", "number"),
    ("We found r = −.45, p < .001.", ".45, p < .001", "number"),
    ("The value fell by -$.45 in May.", ".45 in May", "number"),
    ("The drug was in\u00adeffective in mice.", "effective in mice", "word"),
    ("The drug was in\u00adeffective in mice.", "The drug was in", "word"),
    # A hyphen belongs to the word on both sides of it, a dash and the end of a line do not.
    ("All non-smokers had a lower risk.", "smokers had a lower risk", "word"),
    ("All non\u2010smokers had a lower risk.", "smokers had a lower risk", "word"),
    ("All non\u2011smokers had a lower risk.", "smokers had a lower risk", "word"),
    ("In May the COVID-19 deaths fell.", "19 deaths fell", "word"),
    ("In May the COVID-19 deaths fell.", "In May the COVID", "word"),
    ("In May the COVID-19 deaths fell.", "In May the COVID-", "word"),
    ("It is the well-known one of them.", "It is the well", "word"),
    ("They follow a 5-year plan there.", "They follow a 5", "word"),
    ("They took the risk\u2014smokers had a lower risk.", "smokers had a lower risk", None),
    ("They took the risk\u2014smokers had a lower risk.", "They took the risk", None),
    ("They took the risk\u2013smokers had a lower risk.", "smokers had a lower risk", None),
    ("यह हिन्दी\u2013भाषा का एक पाठ है।", "भाषा का एक पाठ", None),
    ("They took the risk\u2014\nsmokers had a lower risk.", "smokers had a lower risk", None),
    ("They took the risk--smokers had a lower risk.", "smokers had a lower risk", None),
    ("They took the risk\u2014smokers had a lower risk.", "They took the risk\u2014", None),
    ("They took the risk\u2013smokers had a lower risk.", "\u2013smokers had a lower risk", None),
    ("It is in the pages 12-24 of the book.", "24 of the book", None),
    # At the end of a line it joins as well, also with blanks there. A dash and a rule do not.
    ("The non-\nsmokers had a lower risk.", "smokers had a lower", "word"),
    ("The non- \n   smokers had a lower risk.", "smokers had a lower", "word"),
    *((f"The non{hyphen}\nsmokers had a lower risk.", "smokers had a lower", "word") for hyphen in "\u2010\u2011\uff0d\ufe63"),
    ("In May COVID-\n19 deaths fell in it.", "19 deaths fell in it", "word"),
    ("In May COVID-\n19 deaths fell in it.", "In May COVID", "word"),
    ("In May COVID-\n19 deaths fell in it.", "In May COVID-", "word"),
    ("In May COVID-\n19 deaths fell in it.", "In May COVID-\n19 deaths", None),
    ("They follow a 5-\nyear plan there.", "They follow a 5", "word"),
    ("It was in the village -\n5 people died there.", "5 people died there", None),
    ("It was so\n---\n5 people died there.", "5 people died there", None),
    ("They took the risk\u2013 \n  smokers had a lower risk.", "smokers had a lower risk", None),
    ("They took the risk\u2014 \n  smokers had a lower risk.", "smokers had a lower risk", None),
    # An en dash behind a prefix that turns a word around or places it in time is a hyphen, an em dash is not.
    ("Many with non\u2013small cell lung cancer lived.", "small cell lung cancer", "word"),
    ("Many with non\u2013small cell lung cancer lived.", "Many with non", "word"),
    ("Many with non\u2013small cell lung cancer lived.", "Many with non\u2013", "word"),
    ("Many with non\u2013small cell lung cancer lived.", "with non\u2013small cell lung", None),
    ("Many with non\u2013\nsmall cell lung cancer lived.", "small cell lung cancer", "word"),
    ("\u00b9Non\u2012small cell lung cancer is in it.", "small cell lung cancer", "word"),
    ("The pre\u2013COVID-19 levels were lower.", "COVID-19 levels were", "word"),
    ("The pre\u20131990 levels were lower.", "1990 levels were lower", "word"),
    *(
        (f"They saw the {prefix}\u2013war years there.", "war years there", "word")
        for prefix in "Anti post ex semi pseudo nicht pré pós não не экс анти пост псевдо".split()
    ),
    ("Many with non\u2014small cell lung cancer lived.", "small cell lung cancer", None),
    ("They saw the canon\u2013smokers had it there.", "smokers had it there", None),
    ("In May the MH\u2013370 search was ended.", "370 search was ended", None),
    # In front of "and" and the like a hyphen joins nothing.
    *(
        (f"Das Vor{hyphen}{word} Nachteil wurde genannt.", f"{word} Nachteil wurde", None)
        for hyphen in ("-", "\u2010", "\u2011", "\uff0d", "-\n", "- \n  ")
        for word in ("und", "oder", "bzw.", "bzw")
    ),
    ("Das Vor-\nund Nachteil wurde genannt.", "Das Vor", None),
    ("Das Vor-und Nachteil wurde genannt.", "Das Vor-", None),
    ("The low-\nand middle-income countries lag.", "and middle-income countries", None),
    ("The pre-or postnatal care was good.", "or postnatal care", None),
    ("The pre\u2013and postnatal care was good.", "and postnatal care", None),
    ("Los pre-\ny posnatales cuidados son buenos.", "y posnatales cuidados", None),
    ("Los pre-o posnatales cuidados son buenos.", "o posnatales cuidados", None),
    ("Les pré-et postnatals soins sont bons.", "et postnatals soins", None),
    ("Les pré-\nou postnatals soins sont bons.", "ou postnatals soins", None),
    ("Мы видели ввоз-и вывоз товаров там.", "и вывоз товаров", None),
    ("Мы видели ввоз-\nили вывоз товаров там.", "или вывоз товаров", None),
    ("A hit-and-run accident was seen.", "and-run accident", "word"),
    ("It lies in the x-y plane of it.", "y plane of it", "word"),
    ("The type-O blood donors came.", "O blood donors came", "word"),
    ("The brand-Andy label was seen.", "Andy label was seen", "word"),
    # A word that belongs to a number does so with a note behind it and with a line break inside it.
    ("The plan cost 5 million\u00b9 in May.", "The plan cost 5", "number"),
    ("The plan cost 5 million12 in May.", "The plan cost 5", "number"),
    ("The prices rose by 5 percent\u00b9 in May.", "The prices rose by 5", "number"),
    ("The prices rose by 5 per\ncent in May.", "The prices rose by 5", "number"),
    ("The prices rose by 5 \npercent in May.", "The prices rose by 5", "number"),
    ("The plan cost 5 million\u00b9 in May.", "The plan cost 5 million", None),
    ("It was in 2005\n\nMillion is the name of a town.", "It was in 2005", None),
    # Signs directly in front of a number, of its currency or of its point.
    *((f"It was seen in {sign}1% of patients.", "1% of patients", "number") for sign in "<>\u2264\u2265\u2266\u2267\u2a7d\u2a7e\u2248~\u00b1\u2213^"),
    ("It was seen in <=1% of patients.", "1% of patients", "number"),
    ("It was seen in \u223c1% of patients.", "1% of patients", "number"),
    ("It was \u207b5 degrees at night.", "5 degrees at night", "number"),
    ("It was \u20135 degrees at night.", "5 degrees at night", "number"),
    ("The rate rose by ,5 percent in May.", "5 percent in May", "number"),
    ("It cost about ~$5 in all of May.", "$5 in all of May", "number"),
    ("It cost about ~$5 in all of May.", "5 in all of May", "number"),
    ("We found p <.05 in all tests.", ".05 in all tests", "number"),
    ("Enflasyon %12,5 olarak durdu.", "12,5 olarak durdu", "number"),
    *((f"It was {sign}5 degrees at night.", "5 degrees at night", "number") for sign in "\u2010\u2011\ufe63"),
    ("Store it at min.-20 degrees in the dark.", "20 degrees in the dark", "number"),
    ("Store it at min.\u221220 degrees in the dark.", "20 degrees in the dark", "number"),
    # Percent signs that no number is read with.
    ("The rate was 5\u066a in all of it.", "The rate was 5", "number"),
    ("The rate was 5 \u066a in all of it.", "The rate was 5", "number"),
    ("The rate was \u066a5 in all of it.", "5 in all of it", "number"),
    ("The rate was 5\ufe6a in all of it.", "The rate was 5", "number"),
    ("People aged 65+ were asked.", "People aged 65", "number"),
    ("The sum of 5+2 is wanted.", "The sum of 5", None),
    ("They wrote ->5 people came in all.", "5 people came in all", None),
    ("They wrote =>5 people came in all.", "5 people came in all", None),
    ("They wrote ~~5 people~~ in all.", "5 people", None),
    ("They wrote <b>5 people</b> in all.", "5 people", None),
    ("It rose by 5%12 people said so.", "12 people said so", None),
    ("It cost $-5 million in May.", "5 million in May", "number"),
    # Not seen: a plus sign in front, and a tolerance behind.
    ("It rose by +5 percent in May.", "5 percent in May", None),
    ("It was 5\u00b12 degrees at night.", "It was 5", None),
    # Other decimal and thousands signs.
    ("Mortality fell by 2\u00b74% in 2019.", "4% in 2019", "number"),
    ("Mortality fell by 2\u00b74% in 2019.", "Mortality fell by 2", "number"),
    ("The price rose by 2\uff0e4% in 2019.", "4% in 2019", "number"),
    ("In all 1\uff0c200 patients took part.", "200 patients took part", "number"),
    ("In all \u06f2\u066b\u06f4 degrees were seen.", "\u06f4 degrees were seen", "number"),
    ("In all \u0661\u066c\u0662\u0660\u0660 patients came.", "\u0662\u0660\u0660 patients came", "number"),
    ("El paro subió un 2'4% en marzo.", "4% en marzo", "number"),
    ("El paro subió un 2\u20194% en marzo.", "4% en marzo", "number"),
    ("El paro subió un 2'4% en marzo.", "El paro subió un 2", "number"),
    ("El paro subió un 2'4% en marzo.", "El paro subió un 2'", "number"),
    ("In the summer of '69 it was hot.", "69 it was hot", None),
    *((f"Mortality fell by 2{dot}4% in 2019.", "4% in 2019", "number") for dot in "\u2219\u22c5\u2027"),
    # A quotation mark behind a number, with the number of a note behind it, is no decimal sign.
    ("He named \u2018the crisis of 1848\u2019\u00b9\u00b2 in it.", "the crisis of 1848", None),
    ("Er nannte \u201adie Krise von 1848\u2018\u00b9\u00b2 darin.", "die Krise von 1848", None),
    ("He named 'the crisis of 1848'\u00b9\u00b2 in it.", "the crisis of 1848", None),
    ("He named 'the crisis of 1848'\u00b9\u00b2", "the crisis of 1848", None),
    ("The \u2018\u00b9\u2074C dating\u2019 shows an age.", "C dating", "word"),
    ("The \u2018\u00b9\u2074-C dating\u2019 shows an age.", "C dating", "word"),
    # A power belongs to its number or unit.
    ("We counted 1.2 \u00d7 10\u2076 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u00d7 10\u2076 cells in it.", "10\u2076 cells in it", "number"),
    ("We counted 1.2 10\u2076 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2 10\u2076 cells in it.", "10\u2076 cells in it", "number"),
    ("We counted 1.2 x 10^6 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2\u00b710\u2076 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u2219 10\u2076 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u2219 10\u2076 cells in it.", "10\u2076 cells in it", "number"),
    ("We counted 1.2*10**6 cells in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u00d7 10\u22126 of them in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u00d7 10\u22126 of them in it.", "10\u22126 of them", "number"),
    ("In May of 2019 10\u22126 came.", "In May of 2019", None),
    ("In May of 2019 10\u22126 came.", "10\u22126 came", None),
    # A product is one number. Signs that stand for other things, too, make one only with a power of ten.
    ("We counted 1.2 \u00d7 106 cm of it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u00d7 106 cm of it.", "106 cm of it", "number"),
    *(
        (f"We used tiles of 3{sign}4 cm in it.", quote, "number")
        for sign in ("\u00d7", " \u00d7", "\u00d7 ", " \u00d7 ", " x ", " X ", " х ", " Х ", "\\times", " \\times ")
        for quote in ("We used tiles of 3", "4 cm in it")
    ),
    ("We used tiles of 3x 4 cm in it.", "4 cm in it", "number"),
    ("We counted 1.2 x10\u2076 cells in it.", "We counted 1.2", "number"),
    ("Мы взяли 1,2 Х10\u2076 клеток в нём.", "Мы взяли 1,2", "number"),
    ("We counted 1.2 x10\u2076 cells in it.", "We counted 1.2 x10", "number"),
    ("The halo has 1.2\\times10\u2076 of them.", "The halo has 1.2\\times10", "number"),
    ("The halo has 1.2\\cdot10\u2076 of them.", "The halo has 1.2", "number"),
    ("The house has the name Box10\u2076 there.", "the name Box10", None),
    ("We used tiles of 3x4 cm in it.", "We used tiles of 3", "word"),
    ("Мы взяли 1,2 х 10\u00b9\u00b2 клеток в нём.", "Мы взяли 1,2", "number"),
    ("Мы взяли 1,2 х 10\u00b9\u00b2 клеток в нём.", "10\u00b9\u00b2 клеток в нём", "number"),
    ("The halo has 1.2 \\times 10^12 of them.", "The halo has 1.2", "number"),
    ("The halo has 1.2\\times10^12 of them.", "10^12 of them", "number"),
    *(
        (f"The halo has 1.2{sign}10^12 of them.", quote, "number")
        for sign in (" \u00b7 ", " \u22c5 ", " \u2219 ", " * ", " \\cdot ", "\\cdot")
        for quote in ("The halo has 1.2", "10^12 of them")
    ),
    *(
        (f"We counted (1.2 \u00b1 0.3){sign}10\u2076 cells in it.", quote, "number")
        for sign in ("\u00d7", " \u00d7 ", "x", " x ", " \u00b7 ")
        for quote in ("We counted (1.2 \u00b1 0.3)", "10\u2076 cells in it")
    ),
    ("We counted 1.2 \u00b7 10\u22126 of them in it.", "We counted 1.2", "number"),
    ("We counted 1.2 \u00b7 10\u22126 of them in it.", "10\u22126 of them", "number"),
    ("We counted [1.2, 1.4] \u00d7 106 cells in it.", "We counted [1.2, 1.4]", "number"),
    ("We counted [1.2, 1.4] \u00d7 106 cells in it.", "106 cells in it", "number"),
    ("Read on 28 December 2026 \u00b7 12 min read", "on 28 December 2026", None),
    ("Read on 28 December 2026 \u00b7 12 min read", "12 min read", None),
    ("More is known (see Table 2) 10\u2076 cells died.", "10\u2076 cells died", None),
    ("More is known (see Table 2) 10\u2076 cells died.", "is known (see Table 2)", None),
    ("For all n over 5 x1 is the best one.", "For all n over 5", None),
    ("They ran Mac OS X 10 on all of it.", "10 on all of it", None),
    ("A magnification of \u00d7 40 was used.", "40 was used", None),
    ("The plant made 10**9 doses last year.", "9 doses last year", "number"),
    ("The hole has 10^6 solar masses.", "6 solar masses", "number"),
    ("The hole has 10**6 solar masses.", "The hole has 10", "number"),
    ("There are 2^n of them in all.", "There are 2", "number"),
    ("It fell at 9.8 metres per second\u00b2 there.", "9.8 metres per second", "word"),
    ("It fell at 9.8 metres per second2 there.", "9.8 metres per second", "word"),
    ("Es fiel mit 9,8 Metern pro Sekunde\u00b2 herab.", "9,8 Metern pro Sekunde", "word"),
    ("They were gone within a second\u00b2 there.", "gone within a second", None),
    ("The survey covers 2,000 deg\u00b2 of sky.", "survey covers 2,000 deg", "word"),
    ("The forcing was 2.7 W m\u207b\u00b2 in all.", "forcing was 2.7 W m", "word"),
    ("The forcing was 2.7 W m\u22122 in all.", "forcing was 2.7 W m", "word"),
    ("The core has 10 cm^-3 of it in all.", "The core has 10 cm", "word"),
    ("The core has 10 cm^{-3} of it in all.", "The core has 10 cm", "word"),
    ("The core has 10 km^2 of it in all.", "The core has 10 km", "word"),
    ("The value of R^2 was high in all.", "The value of R", "word"),
    ("The dose was 5 mg day^\u22121 in all.", "The dose was 5 mg day", "word"),
    ("The dose was 5 mg day^{-1} in all.", "The dose was 5 mg day", "word"),
    ("We saw fewer insects^12 in all of it.", "We saw fewer insects", None),
    ("It has declined since 2019^[3]^ in all.", "It has declined since 2019", None),
    ("It covers 5 km^[3]^ in all of it.", "It covers 5 km", None),
    # The number of a note behind a year, or the decimals of an amount.
    ("They were free in 1776.13 However, the war went on.", "They were free in 1776.", None),
    ("They were free in 1776.13 However, the war went on.", "They were free in 1776", None),
    ("It fell until the 5.10.2019.13 More is known.", "until the 5.10.2019", None),
    ("It fell until the 5.10.2019.13 More is known.", "until the 5.10.2019.", None),
    ("It declined since 2019.13 \u201cWe need more,\u201d he said.", "It declined since 2019", None),
    ("It declined since 2019.13 (However, more is known.)", "It declined since 2019", "number"),
    ("It declined since 2019.13 [Table 1]", "It declined since 2019.", "number"),
    ("It declined since 2019.13 12 countries met the goal.", "It declined since 2019", "number"),
    ("It declined since 2019.13, 14 However, more is known.", "It declined since 2019", "number"),
    ("It declined since 2019.\u00b9\u00b3 (However, more is known.)", "It declined since 2019", None),
    ("The energy intake was 1850.5 (SD 320.4) kcal.", "energy intake was 1850", "number"),
    ("The energy intake was 1850.5 (SD 320.4) kcal.", "energy intake was 1850.", "number"),
    ("The town of Zurich 1728.9 160 1504346", "The town of Zurich 1728", "number"),
    ("It declined since 2019.13\n\nmore than ever.", "It declined since 2019", None),
    ("It declined since 2019.13\n## Results", "It declined since 2019", None),
    ("It declined since 2019.13\n- One more", "It declined since 2019", None),
    ("It declined since 2019.13", "It declined since 2019", None),
    ("Число падает с 2019.13 Однако известно больше.", "Число падает с 2019", None),
    ("The \u201carea\u201d declined since 2019.13 However, more is known.", "The \u201carea\u201d declined since 2019", None),
    ("The plants produce 1850.5 MW of power.", "The plants produce 1850", "number"),
    ("The plants produce 1850.5 MW of power.", "The plants produce 1850.", "number"),
    ("The plants produce 1850.5 kW of power.", "The plants produce 1850", "number"),
    ("The plants produce 1850.5 KWh of power.", "The plants produce 1850", "number"),
    ("Der Kanton hat 1728.9 Quadratkilometer.", "Der Kanton hat 1728", "number"),
    ("The mean fee was 1850.50 US dollars there.", "The mean fee was 1850", "number"),
    ("The mean fee was 1850.50 Euro there.", "The mean fee was 1850.", "number"),
    ("The mean fee was EUR 1999.95\nPayment is due.", "mean fee was EUR 1999", "number"),
    ("The mean fee was 1999.95 euros in all.", "The mean fee was 1999.", "number"),
    ("The mean fee is Fr. 1850.50 For all of it.", "The mean fee is Fr. 1850", "number"),
    ("The hill is 1850.5 \u00b1 3 high.", "The hill is 1850", "number"),
    ("The methane rose to 1922.5 [\u00b13.3] ppb.", "The methane rose to 1922", "number"),
    ("The two of them are 1850.5 1900.2 in all.", "The two of them are 1850", "number"),
    ("The fee in all: 1999.95\nIt is due.", "The fee in all: 1999", "number"),
    ("The fee in all\n1999.95\nIt is due.", "The fee in all\n1999", "number"),
    ("यह सब 1850.5 रुपये का है।", "यह सब 1850", "number"),  # letters without capitals
    # The number of a note in front of a word.
    ("\u00b9Excludes people in care homes.", "Excludes people in care homes", None),
    ("1Excludes people in care homes.", "Excludes people in care homes", None),
    ("Totals\n12Excludes people in care homes.", "Excludes people in care homes", None),
    ("Totals\n12Excludes people in care homes.", "Totals\n12", "word"),
    ("Notes: \u00b9As of May they are out.", "As of May they are out", None),
    ("\u00b92019 data are not final yet.", "2019 data are not final", None),
    # Of a short word the digits tell whether it can be the symbol of an isotope.
    ("\u00b9A total of 12 schools took part.", "A total of 12", None),
    ("\u00b9\u00b2A total of 12 schools took part.", "A total of 12", None),
    ("\u00b9В 2019 году метод изменился.", "В 2019 году метод", None),
    ("\u00b9I think that it is so.", "I think that it", None),
    ("\u00b9W 2019 roku metoda jest inna.", "W 2019 roku metoda", None),
    ("\u00b9Ne comprend pas les autres.", "Ne comprend pas", None),
    ("\u00b9\u00b2In 2019 the agency changed it.", "In 2019 the agency", None),
    ("\u00b9\u2070EU countries only, without it.", "EU countries only", None),
    *(
        (f"The {digits}{symbol} level was found there.", f"{symbol} level was found", "word")
        for digits, symbol in (
            ("\u00b3", "H"), ("\u00b2", "D"), ("\u00b9\u00b9", "B"), ("\u00b9\u2074", "C"), ("\u00b9\u2075", "N"), ("\u00b9\u2078", "O"), ("\u00b9\u2078", "F"), ("\u00b3\u00b2", "P"),
            ("\u00b3\u2075", "S"), ("\u2074\u2070", "K"), ("\u2075\u00b9", "V"), ("\u2079\u2070", "Y"), ("\u00b9\u00b3\u00b9", "I"), ("\u00b2\u00b3\u2075", "U"), ("\u00b9\u2078\u2074", "W"),
            ("\u2074", "He"), ("\u2077", "Li"), ("\u2077", "Be"), ("\u00b9\u2070", "Be"), ("\u00b9\u2078", "Ne"), ("\u00b2\u00b3", "Na"), ("\u2074\u2070", "Ar"), ("\u2075\u2076", "Fe"), ("\u00b9\u00b3\u2077", "Cs"),
        )
    ),
    ("It is known that 1Excludes people.", "Excludes people", "word"),
    ("1excludes people in care homes.", "excludes people in care", "word"),
    ("3D printing is used in all of it.", "D printing is used", "word"),
    ("The \u00b9\u2074C dating shows an age.", "C dating shows an age", "word"),
    ("The \u00b3He level shows an age.", "He level shows an age", "word"),
    # Only units have powers: "parameters" and "diameter" are words.
    ("We used the default parameters\u00b9\u00b2 in it.", "used the default parameters", None),
    ("We used the default parameters12 in it.", "used the default parameters", None),
    ("We measured the trunk diameter\u00b3 of it.", "measured the trunk diameter", None),
    ("Sie prüften alle Parameter\u00b9 der Studie.", "Sie prüften alle Parameter", None),
    ("On a vu tous les paramètres\u00b9\u00b2 ici.", "a vu tous les paramètres", None),
    ("Мы видели много параметров12 модели.", "видели много параметров", None),
    ("It covers 5 square kilometres\u00b2 there.", "covers 5 square kilometres", "word"),
    ("Mide unos 5 centímetros2 en todo.", "Mide unos 5 centímetros", "word"),
    *(
        (f"Mede uns 5 {unit}\u00b2 em tudo.", f"Mede uns 5 {unit}", "word")
        for unit in "quilômetros quilómetros hectômetros decâmetros centímetros milímetros micrômetros nanômetros".split()
    ),
    ("Sono circa 5 chilometri\u00b2 in tutto.", "Sono circa 5 chilometri", "word"),
    # The "s" of a decade is no second.
    ("Rents doubled in the 1990s\u00b3 and later.", "doubled in the 1990s", None),
    ("Rents doubled in the '90s\u00b3 and later.", "doubled in the '90s", None),
    ("The rents of the 1990s^3 were low there.", "The rents of the 1990s", None),
    ("It fell at 9.8 m/s\u00b2 in all of it.", "It fell at 9.8 m/s", "word"),
    ("Тут всего 5 километров2 земли.", "Тут всего 5 километров", "word"),
    ("We walked for 12 miles\u00b9\u00b2 there.", "We walked for 12 miles", None),
    ("The levels of Ca\u00b2\u207a fell there.", "The levels of Ca", "word"),
    # A formula and a name are no words with a note.
    *((f"The levels of {formula} fell there.", f"The levels of {formula[:2]}", "word") for formula in "CO\u00b2 SO\u00b2 NO\u00b3 CH\u2074 NH\u00b3 PO\u2074".split()),
    ("Der CO\u00b2-Ausstoß sank im Mai.", "Der CO", "word"),
    ("The levels in the US\u00b2 fell there.", "The levels in the US", None),
    ("They all said so\u00b2 in the end.", "They all said so", None),
    ("The levels of CO\u00b9\u00b2 fell there.", "The levels of CO", None),
    ("The 5-HT\u00b2A receptor was blocked.", "A receptor was blocked", "word"),
    ("The Al\u00b2O\u00b3 layer was thin.", "The Al", "word"),
    ("In all 45\u00b9people were asked.", "people were asked", "word"),
    # The dash of a range behind a currency sign or a full stop, and the one of a dialogue.
    ("Tickets kosten 5€\u201310€ pro Person.", "10€ pro Person", None),
    ("Tickets kosten 5 €\u201310 € pro Person.", "10 € pro Person", None),
    ("It is open 9 a.m.\u20135 p.m. on weekdays.", "5 p.m. on weekdays", None),
    ("It is open 1 P.M.-5 P.M. on weekdays.", "5 P.M. on weekdays", None),
    ("Die Messe ist vom 5.\u201310. Mai dort.", "10. Mai dort", None),
    ("El pueblo \u201412 kilómetros al norte\u2014 no.", "12 kilómetros al norte", None),
    ("It is a town--5 miles from the coast.", "5 miles from the coast", None),
    ("It is a town---5 miles from the coast.", "5 miles from the coast", None),
    ("---\n5 people died there.", "5 people died there", None),
    ("It was so\n-----\n5 people died there.", "5 people died there", None),
    # Elsewhere the last of them may be a minus sign.
    ("The odds fell (95% CI -0.52---0.11) in it.", "0.11) in it", "number"),
    ("The odds fell (95% CI -5.2%---1.1%) in it.", "1.1%) in it", "number"),
    ("It was kept at -20\u00b0C--80\u00b0C in it.", "80\u00b0C in it", "number"),
    ("It was kept at -20\u00b0C---80\u00b0C in it.", "80\u00b0C in it", "number"),
    ("It had 10\u00b2--10\u00b3 cells in it.", "10\u00b3 cells in it", "number"),
    ("Growth was --3.1% in all of May.", "3.1% in all of May", "number"),
    ("--3.1% was the growth in May.", "3.1% was the growth", "number"),
    ("Growth of (--$3.1) was seen in it.", "3.1) was seen in", "number"),
    ("About 5--10% of all of them fell.", "10% of all of them fell", "number"),
    ("The odds fell (95% CI -0.52--0.11) in it.", "0.11) in it", "number"),
    ("The odds fell (95% CI \u22120.52\u2013-0.11) in it.", "0.11) in it", "number"),
    ("He called it \u201csafe\u201d.15 patients died in May.", "15 patients died", None),
]


def other_ways(body: str, quote: str) -> dict[str, tuple[str, str]]:
    """A text and a quote of it, changed so that only a normalized form of both agrees."""
    at, blank = body.find(quote), quote.find(" ")
    ways = {} if quote.swapcase() == quote else {"other case": (body, quote.swapcase())}
    if blank > 0:
        ways["another blank"] = (body, f"{quote[:blank]}\u00a0{quote[blank + 1:]}")
        if at >= 0:
            ways["line break"] = (f"{body[:at + blank]}\n{body[at + blank + 1:]}", quote)
    if "\u201c" in quote:
        ways["other quotation marks"] = (body, quote.replace("\u201c", '"').replace("\u201d", '"'))
    return ways


# What a quote cuts only where blanks do not count: a year in front of an empty line and a scale word.
CUT_ONLY_THEN = {"It was in 2005\n\nMillion is the name of a town.": "number"}


@pytest.mark.parametrize(("body", "quote", "cut"), NOTES_AND_SIGNS)
def test_notes_signs_and_points_are_told_from_cuts(records, body, quote, cut):
    records.record(body)

    result = records.check(quote)

    assert (result["result"], result.get("cut")) == (("verified", None) if cut is None else ("quote_cut", cut))
    core = VERIFY.load_sibling_module("_claim_findings")._core_claims
    if cut is None:  # it stands there as it is written
        assert core._look_up(core._Source({"id": "a", "complete": True, "texts": [body]}), quote)[0].step == 0
    for way, (text, asked) in other_ways(body, quote).items():
        hit, broken = core._look_up(core._Source({"id": "a", "complete": True, "texts": [text]}), asked)
        assert (broken.wound if hit is None else None) == CUT_ONLY_THEN.get(body, cut), way
    # A long text is searched for whole places with a pattern, which has to say the same.
    form, beside = core._Text(body).form(0), core._Text(body).beside(0)
    needle = core._Text(quote).form(0)
    at = form.find(needle)
    if at < 0:  # it ends inside a word that is broken at the end of a line
        assert cut == "word"
        return
    found = core._whole_place(needle, form.isascii()).match(form, at)
    assert (found is None) == (core._cut(form, at, at + len(needle)) is not None)
    if beside is not None:
        found = core._whole_place(needle, beside.isascii(), True).match(beside, at)
        assert (found is None) == (core._cut_beside(beside, needle, at) is not None)


def test_a_note_is_known_in_the_section_a_quote_names(records):
    records.record("# Text\n\nInsects declined in all\nforests12 of it.\n\n# Costs\n\nThe fee was\n1999.95 euros.\n")

    assert records.check("insects declined in all forests", "Text")["result"] == "verified"
    assert records.check("the fee was 1999", "Costs")["cut"] == "number"


def test_a_quote_that_stands_whole_elsewhere_in_the_place_it_names_is_not_cut(records):
    # The only exact occurrence is inside a number; the whole one differs in case and blanks.
    records.record("The mean rose by 12.4 degrees.\n\nAt night the mean was 4  Degrees.")

    assert records.check("4 degrees")["result"] == "verified"


def test_only_the_named_place_counts(records):
    records.record("# Day\n\nThe mean rose by 12.4 degrees.\n\n# Night\n\nThe fall was 4 degrees.\n")

    assert records.check("4 degrees", "Night")["result"] == "verified"
    cut = records.check("4 degrees", "Day")
    assert (cut["result"], cut["cut"]) == ("quote_cut", "number")


@pytest.mark.parametrize(("title", "body", "hint"), [
    ("Rates rose 12.5 percent", "Nothing else.", "title"),
    ("A record", "<!-- page: 2 -->\nRates rose 12.5 percent.\n", "page 2"),
    # Without a location a quote is looked for in the body, also if the title holds it whole.
    ("5 percent", "Rates rose 12.5 percent.", None),
])
def test_the_place_is_the_one_the_quote_check_takes(records, title, body, hint):
    records.record(body, title=title)

    result = records.check("5 percent", hint)

    assert (result["result"], result.get("cut")) == ("quote_cut", "number")


def test_the_claim_beside_the_quote_changes_nothing(records):
    records.record(RISE)

    assert records.check(CUT, claim="A very long claim. " * 1000)["result"] == "quote_cut"


@pytest.mark.parametrize("incomplete", [
    {"status": "partial"}, {"needs_ocr": True}, {"parse_warnings": ["extraction truncated at the page limit"]},
])
def test_a_quote_that_stands_only_cut_in_an_incomplete_record_is_cut_and_says_what_may_be_missing(records, incomplete):
    records.record(RISE, **incomplete)

    result = records.check(CUT)

    missing, remedy = VERIFY._QUOTE_CUT_IN_PART
    assert (result["result"], result["cut"]) == ("quote_cut", "number")
    assert result["message"] == f"{NUMBER_MESSAGE} {missing}"
    assert result["remediation"] == remedy.format(cut="number")
    assert result["remediation"] != NUMBER_REMEDIATION


@pytest.mark.parametrize("quote", [
    "egrees in May.",  # starts with the first character of the retained text
    "The mean was 2",  # ends with its last
])
def test_where_the_retained_text_starts_or_ends_cuts_nothing(records, quote):
    records.record("egrees in May. The mean was 2", parse_warnings=["extraction truncated at the page limit"])

    assert records.check(quote)["result"] == "verified"


@pytest.mark.parametrize(("body", "quote"), [
    ("The mean rose by 12.4 degrees. " + "word " * 1000, "4 degrees. " + "word " * 900),  # a quote over 4,096 characters
    (RISE + "\n" + "word " * 900_000, CUT),  # a record over 4 MiB
], ids=["quote", "record"])
def test_a_quote_over_a_limit_of_the_check_verifies_as_before_and_is_said_to_be_unchecked(records, body, quote):
    records.record(body)
    assert records.check(quote)["result"] == "verified"
    page = records.root / "wiki" / "questions" / "q.md"
    entry = {"claim": "A claim.", "source_id": "web:a", "quote": quote}
    page.write_text("---\n" + yaml.safe_dump({"type": "question", "grounding": [entry]}) + "---\n", encoding="utf-8")

    report = VERIFY.run_verify(records.root, ["q"])

    assert report["overall_result"] == "verified"
    row = report["claim_checks"]["questions"][0]["claims"][0]
    assert row["status"] == "not_checked"
    assert "The limit is" in row["reasons"][0]["message"]


def test_a_record_is_prepared_once_for_all_its_entries(records):
    records.record("The Mean rose.\n" * 2000 + "".join(f"Station {number} read 1{number}.\n" for number in range(20)))
    core = VERIFY.load_sibling_module("_claim_findings")._core_claims
    forms, made = core._Text.form, []

    def counting(text, step):
        if step and text._forms is None:
            made.append(len(text.raw))
        return forms(text, step)

    cache = VERIFY.EvidenceCache()
    with mock.patch.object(core._Text, "form", counting):
        results = [records.check(f"station {number} read", cache=cache)["result"] for number in range(20)]

    assert results == ["verified"] * 20
    assert len([size for size in made if size > 1000]) == 1


def test_the_command_fails_and_stamps_nothing(records, capsys):
    records.record(RISE)
    page = records.root / "wiki" / "questions" / "q.md"
    entry = {"claim": "The rise was 4 degrees.", "source_id": "web:a", "quote": CUT}
    page.write_text("---\n" + yaml.safe_dump({"type": "question", "grounding": [entry]}) + "---\n", encoding="utf-8")
    before = page.read_bytes()
    arguments = ["--project-root", str(records.root), "--slug", "q"]

    assert VERIFY.main(arguments) == VERIFY.EXIT_NOT_VERIFIED
    report = json.loads(capsys.readouterr().out)
    assert (report["overall_result"], report["counts"]["failed"]) == ("not_verified", 1)
    assert report["questions"][0]["all_verified"] is False
    findings = report["claim_checks"]["questions"][0]["claims"][0]["findings"]
    assert "quote_cuts_number" in [finding["code"] for finding in findings]

    assert VERIFY.main([*arguments, "--write", "--verified-by", "second-agent"]) == VERIFY.EXIT_INVALID
    refused = json.loads(capsys.readouterr().err)
    assert refused["error_code"] == "GROUNDING_QUOTE_INVALID"
    assert page.read_bytes() == before


class AnswerWithACutQuoteTests(GroundingWriteFixture):
    def test_answering_with_required_grounding_is_refused(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            target = self.make_workspace(root)
            record = next((target / "sources" / "normalized").glob("web--*.md"))
            record.write_text(record.read_text(encoding="utf-8") + f"\n{RISE}\n", encoding="utf-8")
            entry = {"claim": "The rise was 4 degrees.", "source_id": QUOTE_SOURCE, "quote": CUT}
            code, _, stderr = self.run_grounding_set(target, self.grounding_file(root, [entry]))
            self.assertEqual(0, code, stderr)
            before = self.page_bytes(target)

            code, payload, _ = self.run_answer(
                target, "--require-grounding", "--source-id", QUOTE_SOURCE, "--confidence", "high",
                "--evidence-strength", "single_source",
            )

            self.assertNotEqual(0, code)
            self.assertEqual("GROUNDING_QUOTE_INVALID", payload["error_code"])
            self.assertEqual(["quote_cut"], [failure["result"] for failure in payload["details"]["failures"]])
            self.assertEqual(before, self.page_bytes(target))
            self.assertEqual("in_progress", self.frontmatter(target)["status"], SLUG)


class PublicationOfACutQuoteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = PublicationReadinessTests().init_workspace(Path(temporary.name)).resolve()
        write_ship_ready_vendor_fixture(self.root, more_text=RISE)

    def quote(self, quote: str) -> None:
        page = self.root / "wiki" / "questions" / "vendor-product-spec.md"
        text, count = re.subn(r"(?m)^    quote: .*$", f"    quote: {quote}", page.read_text(encoding="utf-8"))
        self.assertEqual(1, count)
        page.write_text(text, encoding="utf-8")

    def publication(self) -> tuple[int, dict, dict]:
        exported = EXPORT.build_export(self.root, None)["questions"][0]
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = READINESS.main(["--project-root", str(self.root)])
        return code, json.loads(stdout.getvalue()), exported

    def test_the_answer_is_exported_as_unverified_and_not_shipped(self):
        self.quote("2.4 degrees in May")
        code, document, exported = self.publication()
        self.assertEqual((0, "ship"), (code, document["verdict"]), document["reasons"])
        self.assertTrue(exported["grounding_verification"]["all_verified"])

        self.quote(CUT)
        code, document, exported = self.publication()

        self.assertFalse(exported["grounding_verification"]["all_verified"])
        self.assertEqual("quote_cut", exported["grounding_verification"]["grounding"][0]["result"])
        self.assertEqual("no_ship", document["verdict"])
        self.assertNotEqual(0, code)
        self.assertEqual(
            ["vendor-product-spec grounding claim The product spec is vendor-controlled. from "
             "web:vendor-official-product-spec returned quote_cut."],
            document["reasons"]["grounding"],
        )


@pytest.mark.parametrize("host", [{"record_text": RISE}], ids=["rise"], indirect=True)
@pytest.mark.parametrize(("quote", "passes"), [("2.4 degrees in May", True), (CUT, False)], ids=["whole", "cut"])
def test_strict_publication_does_not_accept_a_claim_whose_quote_is_cut(host, quote, passes):
    host.claims["claims"][0]["evidence"][0]["quote"] = quote
    save_claims(host)
    review(host)

    result = CORE.publication(host.root)

    assert (result["verdict"] == "ship") is passes, result
    reasons = {reason for row in result["questions"][0]["unresolved_claims"] for reason in row["reasons"]}
    assert ("strict_grounding_failed" in reasons) is not passes
    policy = CORE.resolve_policy(host.root, host.config)
    with USAGE.current_view(host.root, host.config) as view:
        capture, manifest, _basis = CORE.selection_inputs(host.root, host.config, policy, view=view)
        summary = CORE.sibling("coverage_manifest").coverage_summary_for_question(
            host.root, host.config, QUESTION, {"coverage_required": True})
        # The review of dependent claims derives its own facts.
        facts = CORE.sibling("_review_dependencies")._facts(
            host.root, host.config, policy, capture, manifest["claims"], {QUESTION: summary}, None, view)
    assert facts[0]["reasons"] == ([] if passes else ["strict_grounding_failed"])


def test_no_correct_quote_of_the_labelled_pairs_is_cut(records):
    texts = sorted({pair.text for pair in labelled.pairs()})
    for text in texts:
        records.record("\n\n".join(labelled.passages(text)), name=text.replace(".", "-"))
    cache = VERIFY.EvidenceCache()

    results = [
        records.check(quote, name=pair.text.replace(".", "-"), cache=cache)["result"]
        for pair in labelled.pairs()
        for quote in pair.quotes
    ]

    assert results.count("quote_cut") == 0
    assert results.count("verified") > 500
