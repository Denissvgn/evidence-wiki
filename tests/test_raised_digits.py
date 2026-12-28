"""Raised and lowered digits keep their meaning, from the source to the quote check."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from datetime import datetime, timezone

import pytest
import yaml

from evidence_wiki import Workspace
from evidence_wiki.pack_discovery import owner
from tests._docx_fixture import document
from tests._script_loader import load_script
from tests.test_cut_quotes import VERIFY, Records
from tests.test_pack_migrations import initialize

NORMALIZE = load_script("raised_digits_normalize", "normalize_sources.py")


def extract(body: str):
    parser = NORMALIZE.HTMLContentExtractor()
    parser.feed(f"<html><body>{body}</body></html>")
    parser.close()
    return parser


def text_of(body: str) -> str:
    return NORMALIZE.normalize_html_body_text(extract(body).text_chunks)


@pytest.mark.parametrize(("page", "stored"), [
    ("10<sup>6</sup> cells", "10⁶ cells"),
    ("in insects<sup>12</sup> and", "in insects¹² and"),
    ("CO<sub>2</sub> level", "CO₂ level"),
    ("H<sub>2</sub>O", "H₂O"),
    ("km<sup>2</sup>", "km²"),
    ("m s<sup>&minus;1</sup>", "m s⁻¹"),
    ("10<sup>-6</sup> M", "10⁻⁶ M"),
    ("10<sup>\u20136</sup> M", "10⁻⁶ M"),
    ("Na<sup>+</sup> and SO<sub>4</sub><sup>2&minus;</sup>", "Na⁺ and SO₄²⁻"),
    ("insects<sup><a href='#r12'>12</a></sup>.", "insects¹²."),
    ("2019.<sup>13</sup> However", "2019.¹³ However"),
    ("cities<sup>1,2</sup>", "cities¹,²"),
    # A dash between two numbers is a range.
    ("refs<sup><a>12</a>\u2013<a>15</a></sup>", "refs¹²\u2013¹⁵"),
    ("1<sup>1</sup>/<sub>2</sub> cups", "1 1/2 cups"),
    ("<sup>3</sup>&frasl;<sub>4</sub> of it", "3\u20444 of it"),
    # Only two plain numbers with the line directly between them are a fraction.
    ("<sup>1,2</sup>/<sub>3</sub>", "¹,²/₃"),
    ("<sup>1</sup>/<sub>2+</sub>", "¹/₂₊"),
    ("<sup>1</sup>/<b>x</b><sub>2</sub>", "¹/x₂"),
    # A blank of its own beside the line is no part of the fraction; more parts than these are not looked at.
    ("<sup>1</sup> <span>/</span><sub>2</sub>", "1/2"),
    ("<sup>1</sup> <span>/</span> <sub>2</sub>", "1/2"),
    ("<sup>1</sup> <b>/</b> <math></math><sub>2</sub>", "¹ / ₂"),
])
def test_a_web_page_keeps_raised_and_lowered_digits(page, stored):
    assert text_of(f"<p>{page}</p>") == stored


@pytest.mark.parametrize(("page", "stored"), [
    ("5<sup>th</sup> of May", "5th of May"),
    ("cities<sup>[3]</sup>", "cities[3]"),
    ("TM<sup>TM</sup> 20<sup>&#176;</sup>C y<sup>\u2014</sup>", "TMTM 20°C y\u2014"),
    ("<sup>\u00b12</sup>", "±2"),
    # Never closed, empty, or closed only in another block.
    ("10<sup>6 cells", "106 cells"),
    ("x<sup/>5", "x5"),
    ("<table><tr><td>a<sup>1</td><td>25</td></tr></table></sup>", "a1\n\n25"),
    ("10<sup><style>.a{}</style>th</sup>", "10th"),
    # Tags that overlap or close nothing open nothing either.
    ("x<sup><sub></sup>2</sub>", "x2"),
    ("x<sup></sup>2</sup>", "x2"),
    ("x<sup/>5</sup>", "x5"),
    ("<sup>1</sup><h2>/<sub>2</sub></h2>", "¹\n/₂"),
])
def test_everything_else_stays_as_read(page, stored):
    assert text_of(f"<div>{page}</div>") == stored


def test_a_heading_keeps_its_spacing_and_gets_the_digits():
    parser = extract("<h1>CO<sub>2</sub> and 10<sup><a>6</a></sup></h1><p>x</p>")

    assert parser.outline == [(2, "CO ₂ and 10 ⁶")]
    assert parser.first_heading_as_read == "CO 2 and 10 6"


def test_many_unclosed_elements_cost_no_more_than_a_few():
    parser = extract("<sup>1 " * 20)

    assert len(parser._open_shifts) == NORMALIZE.HTML_MAX_OPEN_SHIFTS


@pytest.mark.parametrize(("page", "stored", "as_read"), [
    ("<b>10</b> <b>20</b>", "10 20", "1020"),
    ("<a>Smith</a> <a>Jones</a>", "Smith Jones", "SmithJones"),
    ("<b>10</b> <sup>14</sup>C", "10 ¹⁴C", "1014C"),
    ("<span>a</span>\n  <span>b</span>\n  <span>c</span>", "a b c", "abc"),
    ("<span>a</span>&nbsp;<!-- --> <span>b</span>", "a b", "ab"),
    # Nothing to add where a blank or a line stands already.
    ("<b>a </b> <b>b</b></p> <p> <b>c</b> d", "a b\n\nc d", "a b\n\nc d"),
])
def test_blanks_between_elements_are_kept_and_the_classification_reads_as_before(page, stored, as_read):
    parser = extract(f"<p>{page}</p>")

    assert NORMALIZE.normalize_html_body_text(parser.text_chunks) == stored
    assert NORMALIZE.normalize_html_body_text(parser.chunks_as_read()) == as_read


def normalize_page(tmp_path, html: str):
    path = tmp_path / "raw/web/page.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    record = {"id": "web:page", "kind": "html", "raw_paths": ["raw/web/page.html"]}
    return NORMALIZE.normalize_html_record(tmp_path, record)


@pytest.mark.parametrize("html", [
    "<title>Status</title><p>Error <sup>404</sup></p>",
    "<h1><sup>404</sup></h1><p>Gone.</p>",
])
def test_a_page_is_judged_on_its_digits_as_read(tmp_path, html):
    source = normalize_page(tmp_path, html)

    assert "⁴⁰⁴" in source.extracted_text
    assert source.record["unusable_evidence_reasons"] == ["html_error_page:not_found"]


def run(text: str, setting: str | None = None) -> str:
    properties = f'<w:rPr><w:vertAlign w:val="{setting}"/></w:rPr>' if setting else ""
    return f'<w:r>{properties}<w:t xml:space="preserve">{text}</w:t></w:r>'


@pytest.mark.parametrize(("runs", "stored"), [
    (run("10") + run("6", "superscript") + run(" cells CO") + run("2", "subscript"), "10⁶ cells CO₂"),
    # One number over several runs, as Word leaves them.
    (run("10") + run("-", "superscript") + run("6", "superscript"), "10⁻⁶"),
    (run("p") + run("1", "superscript") + run("-", "superscript") + run("3", "superscript"), "p¹-³"),
    (run("12") + run("12", "superscript") + run("a", "superscript"), "1212a"),
    (run("5") + run("th", "superscript") + run("x", "baseline") + run("2"), "5thx2"),
    (run("1") + run("1", "superscript") + run("/") + run("2", "subscript") + run(" cup"), "1 1/2 cup"),
    (f'<w:hyperlink>{run("12", "superscript")}</w:hyperlink>', "¹²"),
])
def test_a_word_document_keeps_raised_and_lowered_digits(runs, stored):
    assert owner("_docx_capture").extract(document(f"<w:p>{runs}</w:p>"))["text"] == stored


def math(*parts: str) -> str:
    return "<math>" + "".join(parts) + "</math>"


def element(name: str, *parts: str) -> str:
    return f"<{name}>" + "".join(parts) + f"</{name}>"


def mn(text: str) -> str:
    return element("mn", text)


def mi(text: str) -> str:
    return element("mi", text)


def mo(text: str) -> str:
    return element("mo", text)


POWER = element("msup", mn("10"), mn("6"))
TIMES = mo("\u2062")
SUM = element("munderover", mo("\u2211"), element("mrow", mi("i"), mo("="), mn("1")), mn("10"))
HALF = element("mfrac", mn("1"), mn("2"))
# As arXiv pages (LaTeXML) and Wikipedia have a formula: what it shows, and the same again in other notations.
ANNOTATED = (
    '<math alttext="3.2\\times 10^{-6}"><semantics><mrow><mn>3.2</mn><mo>\u00d7</mo><msup><mn>10</mn><mrow><mo>\u2212</mo>'
    '<mn>6</mn></mrow></msup></mrow><annotation encoding="application/x-tex">3.2\\times 10^{-6}</annotation>'
    '<annotation-xml encoding="MathML-Content"><apply><cn>3.2</cn></apply></annotation-xml></semantics></math>'
)


@pytest.mark.parametrize(("page", "stored"), [
    (ANNOTATED, "3.2\u00d710\u207b\u2076"),
    (math(POWER), "10⁶"),
    (f"<mml:math>{element('mml:msup', '<mml:mn>10</mml:mn>', '<mml:mn>6</mml:mn>')}</mml:math>", "10⁶"),
    (math("\n  <msup>\n    <mn>10</mn>\n    <mn> 6 </mn>\n  </msup>\n"), "10⁶"),
    (math(element("msup", mn("2"), mi("n"))), "2^n"),
    (math(element("msup", mn("2"), element("mrow", mi("n"), mo("\u2212"), mn("1")))), "2^(n\u22121)"),
    (math(element("msub", mi("T"), mi("max"))), "T_max"),
    (math(element("msup", mi("x"), mo("\u2032")), element("msup", mn("90"), mo("\u2218"))), "x\u203290\u2218"),
    (math(element("msubsup", mi("x"), mi("i"), mn("2"))), "x_i²"),
    (math(element("msup", element("msup", mi("x"), mn("2")), mn("3"))), "(x²)³"),
    (math(element("msup", HALF, mn("2"))), "(1/2)²"),
    (math(HALF), "1/2"),
    ("1" + math(HALF), "1 1/2"),
    (math(mn("1"), HALF, mn("3")), "1 1/2 3"),
    (math(HALF) + "3 more", "1/2 3 more"),
    (math(element("mfrac", element("mrow", mi("a"), mo("+"), mi("b")), mn("2"))), "(a+b)/2"),
    (math('<mfrac linethickness="0pt">', mi("n"), mi("k"), "</mfrac>"), "n k"),
    (math(element("msqrt", mn("2"))), "√2"),
    (math(element("msqrt", mi("a"), mo("+"), mi("b"))), "√(a+b)"),
    ("2" + math(element("mroot", mn("8"), mn("3"))), "2 ³√8"),
    (math(element("mover", mn("12"), mn("34"))), "12 34"),
    (math(element("mtable", element("mtr", element("mtd", mn("12")), element("mtd", mn("34"))),
                  element("mtr", element("mtd", mn("56"))))), "12 34 56"),
    # What stands apart inside stands apart outside.
    (math(SUM, element("msup", mn("2"), mi("i"))), "\u2211 i=1 10 2^i"),
    (math(SUM, mn("3")), "\u2211 i=1 10 3"),
    ("5" + math(element("mover", mn("1"), mn("2"))) + "6", "5 1 2 6"),
    # An invisible operator is written as nothing, or as a blank between two digits.
    (math(mn("2"), TIMES, element("msup", mn("10"), mn("6"))), "2 10⁶"),
    (math(mn("2"), TIMES, element("msup", mi("x"), mn("2"))), "2x²"),
    (math(mn("1"), TIMES, mn("000")), "1 000"),
    # A letter, a bracket or a root behind a fraction, a root or a spelled script would be read into it.
    (math(element("msup", mi("e"), mi("x")), TIMES, mi("y")), "e^x y"),
    (math(element("msup", mi("e"), element("mrow", mi("x"), TIMES, mi("y")))), "e^(xy)"),
    (math(HALF, TIMES, mi("y")), "1/2 y"),
    (math(element("mfrac", mn("1"), element("mrow", mi("x"), TIMES, mi("y")))), "1/(xy)"),
    (math(element("msqrt", mi("a")), TIMES, mi("b")), "√a b"),
    (math(element("msqrt", mi("a"), TIMES, mi("b"))), "√(ab)"),
    (math(element("msup", mn("2"), mi("n")), mn("3")), "2^n 3"),
    (math(HALF, mo("("), mi("x"), mo(")")), "1/2 (x)"),
    (math(HALF) + "<i>s</i>", "1/2 s"),
    # One pair of brackets is enough, and two pairs are not one.
    (math(element("msup", mi("x"), element("mrow", mo("("), mi("i"), mo(")")))), "x^(i)"),
    (math(element("msup", mn("2"), element("mrow", mo("("), mi("a"), mo(")"), mo("+"), mo("("), mi("b"), mo(")")))),
     "2^((a)+(b))"),
    # An ordinal is no power.
    (math(element("msup", mn("5"), mi("th"))) + " and " + math(element("msup", mi("n"), mi("th"))), "5th and n^th"),
    # A stray end tag is ignored, and an element that holds no text takes no end tag.
    (math(element("msup", mn("10"), "</span>", mn("6"))), "10⁶"),
    (math(element("msup", "<mn>10<wbr></mn>", mn("6"))), "10⁶"),
])
def test_a_formula_of_a_web_page_keeps_its_parts(page, stored):
    assert text_of(f"<p>{page}</p>") == stored


@pytest.mark.parametrize(("page", "stored"), [
    # Not closed before the next block, too deep, or with the wrong number of parts.
    ("<p><math><msup><mn>10</mn><mn>6</mn></msup><annotation>10^6</annotation></p><p>x</p>", "106\n\nx"),
    ("<math><msup><mn>10</mn><mn>6</mn></math>", "106"),
    (math("<mrow>" * 40, POWER, "</mrow>" * 40, element("annotation", "10^6")), "106"),
    (math(element("msup", mn("10")), element("annotation", "10^6")), "10"),
    ("<math>\n <msup>\n  <mn>10</mn>\n  <mn>6</mn>\n</math>", "106"),  # and without the blanks of its source
    # An element closed around one that is still open.
    ("<math><msup><mn>10</mn><mn>6</msup></mn></msup></math>", "106"),
])
def test_a_broken_formula_is_read_as_before_without_its_annotations(page, stored):
    assert text_of(page) == stored


KATEX = (
    '<span class="katex"><span class="katex-mathml">'
    + math("<semantics>", POWER, element("annotation", "10^6"), "</semantics>")
    + '</span><span class="katex-html" aria-hidden="true"><span class="base"><span>10</span><span>6</span></span>'
    + "</span></span>"
)
MATHJAX_3 = (
    '<mjx-container><mjx-math aria-hidden="true"><mjx-c>106</mjx-c></mjx-math><mjx-assistive-mml>' + math(POWER)
    + "</mjx-assistive-mml></mjx-container>"
)
MATHJAX_2 = (
    '<span class="MathJax"><nobr aria-hidden="true"><span>106</span></nobr><span class="MJX_Assistive_MathML">'
    + math(POWER) + "</span></span>"
)


@pytest.mark.parametrize(("page", "stored"), [
    (f"<b>of</b> {KATEX} cells", "of 10⁶ cells"),
    (f"<b>of</b> {MATHJAX_3} cells", "of 10⁶ cells"),
    (f"<b>of</b> {MATHJAX_2} cells", "of 10⁶ cells"),
    (f"{MATHJAX_2}{MATHJAX_2}", "10⁶10⁶"),
    # What follows the copy is still kept apart from the formula.
    (KATEX.replace(POWER, element("msup", mn("2"), mi("n"))) + "<b>3</b>", "2^n 3"),
    # A copy without its MathML beside it is all there is.
    ('<span class="katex-html">106</span> cells', "106 cells"),
    ('<nobr aria-hidden="true">106</nobr> cells, ' + math(POWER), "106 cells, 10⁶"),
    (math(POWER) + ' or <span class="katex-html">106</span>', "10⁶ or 106"),
    ("<nobr>Eq.</nobr> " + math(POWER), "Eq. 10⁶"),
    # An empty element inside the copy does not keep it open.
    (KATEX.replace('<span class="base">', '<span class="strut"/><span class="base">') + " cells", "10⁶ cells"),
])
def test_the_copy_of_a_formula_beside_its_mathml_is_left_out(page, stored):
    assert text_of(f"<p>{page}</p>") == stored


def test_the_classification_reads_the_copy_that_is_left_out():
    parser = extract(f"<p>{MATHJAX_3}</p>")

    assert NORMALIZE.normalize_html_body_text(parser.chunks_as_read()) == "106106"


@pytest.mark.parametrize(("page", "stored", "as_read"), [
    ("<h2>Section 1</h2>2019 was", "Section 1\n2019 was", "Section 12019 was"),
    ("text 5<h3>6 apples</h3>7", "text 5\n6 apples\n7", "text 56 apples7"),
    ("<div>a </div><h1>b</h1> <b>c</b>", "a\nb\nc", "a\nbc"),
    (f"<h2>{math(POWER)}</h2>cells", "10⁶\ncells", "106cells"),
    # Where a line stands already, no other is added.
    ("<p>x</p>\n<h2>T</h2>\n<p>y</p>", "x\nT\ny", "x\nT\ny"),
    ("a\n<h2>b</h2>\nc", "a\nb\nc", "a\nb\nc"),
    ("<h2>b</h2><p>c</p>", "b\nc", "b\nc"),
    ("<p>x</p> <math></math><h2>T</h2>", "x\nT", "x\nT"),
    # A line written for a heading gives way where only an empty formula has followed it.
    ("<h2>T</h2><math></math><p>c</p>", "T\nc", "T\nc"),
    ("<h2>T</h2><math></math>\n  c", "T\nc", "T\nc"),
])
def test_text_beside_a_heading_does_not_run_into_it(page, stored, as_read):
    parser = extract(page)

    assert NORMALIZE.normalize_html_body_text(parser.text_chunks) == stored
    assert NORMALIZE.normalize_html_body_text(parser.chunks_as_read()) == as_read


COPY = '<span class="katex-html">106</span>'


@pytest.mark.parametrize(("page", "stored"), [
    # MathML without a line repeats nothing, so that the copy is all there is.
    (math() + COPY, "106"),
    (math(element("annotation", "10^6")) + COPY, "106"),
    (math(element("msup", mn("10"))) + COPY, "10106"),
    ('<nobr aria-hidden="true">106</nobr>' + math(), "106"),
    # A formula has one copy.
    (math(POWER) + COPY + COPY, "10⁶106"),
    # An ordinal whose number stands outside the formula.
    ("5" + math(element("msup", "<mrow></mrow>", mi("th"))) + " and 21" + math(element("msup", mi(""), mi("st"))),
     "5th and 21st"),
])
def test_a_copy_is_left_out_only_for_a_formula_that_says_the_same(page, stored):
    assert text_of(f"<p>{page}</p>") == stored


def test_a_formula_in_a_heading_is_one_line_in_the_outline_too():
    parser = extract(f"<h2>Why {math(POWER, element('annotation', '10^6'))} cells</h2>")

    assert parser.outline == [(3, "Why 10⁶ cells")]
    assert parser.first_heading_as_read == "Why 10 6 10^6 cells"


@pytest.mark.parametrize("html", [
    f"<title>Status</title><p>{math(mi('x'), element('annotation', 'error 404'))}</p>",
    f"<h1>{math(element('annotation', 'Page not found'))}</h1><p>Gone.</p>",
])
def test_a_page_is_judged_with_the_annotations_it_no_longer_stores(tmp_path, html):
    source = normalize_page(tmp_path, html)

    assert "404" not in source.extracted_text and "not found" not in source.extracted_text
    assert source.record["unusable_evidence_reasons"] == ["html_error_page:not_found"]


@pytest.mark.parametrize(("source", "stored"), [
    (r"\frac{1}{2} of patients", "1/2 of patients"),
    (r"\tfrac12 \dfrac{3}{4} \cfrac[l]{5}{6} \nicefrac{1}{8} \sfrac{7}{8}", "1/2 3/4 5/6 1/8 7/8"),
    (r"$1\frac{1}{2}$ cups", "1 1/2 cups"),
    (r"\frac{1}{2}3 and \frac{1}{2}\frac{1}{3}", "1/2 3 and 1/2 1/3"),
    (r"e^{x} and \textbf{\nicefrac{1}{2}}", "e^x and 1/2"),
    (r"1\,000 people, 3\,mm", "1\u202f000 people, 3\\,mm"),
    # Their commands stay visible: other fractions, and where "1/2" would be read as something else.
    (r"\frac{a}{2} and \sqrt{2}", r"\fraca2 and \sqrt2"),
    (r"x^\frac{1}{2}", r"x^\frac12"),
    (r"e^{-\frac{1}{2}x}", r"e^-\frac12x"),
    (r"\frac{1}{2}^{2}", r"\frac12^2"),
    (r"\frac{3}{\frac{1}{2}}", r"\frac3\frac12"),
    (r"\sqrt{\frac{1}{2}}", r"\sqrt\frac12"),
    (r"x\textsuperscript{\frac12}", r"x\frac12"),
    # A number in front or behind, whatever braces and commands stand between them.
    (r"$x^{2}\frac{3}{4}$ and $10^{6}\tfrac{1}{2}$", "x^2 3/4 and 10^6 1/2"),
    (r"\textbf{3}\frac{1}{2} cups, 3\textbf{\frac12}", "3 1/2 cups, 3 1/2"),
    (r"\frac{1}{2}\textbf{3} and \frac{1}{2}{3}", "1/2 3 and 1/2 3"),
    (r"\textbf{1}\textsuperscript{1}/\textsubscript{2}", "1 1/2"),
    (r"CO\textsubscript{2}\frac12", "CO₂ 1/2"),
    # Brackets where a "/" stands beside the fraction.
    (r"5/\frac{1}{2} and \frac{1}{2} / 5", "5/(1/2) and (1/2) / 5"),
    (r"\frac12/\frac13", "(1/2)/(1/3)"),
    # An optional argument is short.
    (r"a\\[2pt]b", "a\nb"),
    ("a\\\\[" + "x" * 70 + "]b", "a\n[" + "x" * 70 + "]b"),
])
def test_latex_writes_a_fraction_of_two_numbers_as_one(source, stored):
    assert NORMALIZE.latex_to_plain(source) == stored


@pytest.mark.parametrize(("source", "stored"), [
    (r"insects\textsuperscript{12}", "insects¹²"),
    (r"CO\textsubscript{2}", "CO₂"),
    (r"m s\textsuperscript{$-1$}", "m s⁻¹"),
    (r"pages 3\textsuperscript{12--15}", "pages 3¹²--¹⁵"),
    (r"1\textsuperscript{1}/\textsubscript{2} cup", "1 1/2 cup"),
    (r"5\textsuperscript{th} and \textsuperscript{*}", "5th and *"),
    (r"T\textsubscript{max}", r"T\textsubscriptmax"),
    # Not covered: the digits of formulas stay as they are written.
    (r"$10^{6}$ and CO$_2$", "10^6 and CO_2"),
])
def test_latex_keeps_raised_and_lowered_digits(source, stored):
    assert NORMALIZE.latex_to_plain(source) == stored


def test_affiliation_numbers_are_still_no_part_of_an_author():
    block = r"Ada Lovelace\textsuperscript{1,2}, Alan Turing\textsuperscript{3}*"

    assert NORMALIZE.split_author_block(block) == ["Ada Lovelace", "Alan Turing"]


# A quote with plain digits where the source has raised ones behind a number says another number.
@pytest.mark.parametrize(("body", "quote", "cut"), [
    ("There were 10⁶ cells.", "106 cells", "number"),
    ("There were 10⁶ cells.", "there  WERE 106", "number"),
    # The other way round: the record holds a plain digit, which a quote must not raise.
    ("There were 106 cells.", "10⁶ cells", "number"),
    ("A dose of 10\u22126 M was used.", "10⁻⁶ M", "number"),
    # The minus sign as a page writes it, which is what a raised one is normalized to.
    ("A dose of 10⁻⁶ M was used.", "10\u22126 M", "number"),
    ("Cases rose in 2019¹³ and after.", "rose in 201913", "number"),
    ("There were 10⁶ cells.", "10⁶ cells", None),
    ("There were  10⁶ cells.", "there were 10⁶", None),
    ("A dose of 10⁻⁶ M was used.", "a DOSE of 10⁻⁶ M", None),
    # The mark of a note behind the passage is none of the quote's business.
    ("Cases rose in 2019¹³ and after.", "rose in 2019", None),
    ("The area declined since 2019.¹³ However, more is known.", "since 2019.13 However", None),
    # Behind a letter, raised and lowered digits name the same thing.
    ("The CO₂ level rose.", "CO2 level", None),
    ("All insects¹² fell there.", "insects12 fell", None),
    # It stands whole where the source has plain digits, however many other places there are.
    ("There were 10⁶ cells. Later 106 cells were seen.", "106 cells", None),
    ("There were 10⁶ cells. " * 8 + "Later 106 cells were seen.", "106 cells", None),
    # In front of a digit, and lowered beside one, they change a number too.
    ("There were ¹12 people.", "112 people", "number"),
    ("The log₁₀2 of it.", "log102 of it", "number"),
    ("Given in base 101₂.", "base 1012", "number"),
    ("There were 112 people.", "¹12 people", "number"),
    ("There were ¹12  people.", "¹12 people", None),
    ("The C₆₀ molecules.", "C60 molecules", None),
    # As many raised digits, but at other places.
    ("It was 106 and 10⁶ there.", "10⁶ and 106", "number"),
    # The quote has the marks of notes that the record has, and stops before one.
    ("The authors¹² saw\nthat it rose in 2019¹³ and after.", "The authors¹² saw that it rose in 2019", None),
    # Behind the point of a number they make another number, in both directions, and are no part of the number in front.
    ("The mean age was 45.¹³ However, more is known.", "mean age was 45.13", "number"),
    ("The mean age was 45.¹³ However, more is known.", "mean age was 45.13 However", "number"),
    ("The mean age was 45,¹³ which is low.", "mean age was 45,13", "number"),
    ("The mean age was 45.13 However, more is known.", "mean age was 45.¹³", "number"),
    ("The mean age was 45.¹³ However, more is known.", "mean age was 45", None),
    ("The mean age\nwas 45.¹³ However, more is known.", "mean age was 45", None),
    ("The mean age\nwas 45.¹³ However, more is known.", "mean age was 45.", None),
    ("The mean age\nwas 45,¹³ which is low.", "mean age was 45", None),
    ("The mean age\nwas 45.¹³ However, more is known.", "mean age was 45.¹³", None),
    ("The mean age\nwas 45.¹³ However, more is known.", "mean age was 45.¹", "number"),
    # Behind a year they are the number of a note, however they are written, but not behind an amount.
    ("The area declined since 2019.13 However, more is known.", "since 2019.¹³ However", None),
    ("The area\ndeclined since 2019.¹³ However, more is known.", "area declined since 2019", None),
    ("The fee was $2019.¹³ However, more is known.", "The fee was $2019.13", "number"),
    # A digit that is left out behind a digit.
    ("Given in base 101₂.", "in base 101", "number"),
    ("Given\nin base 101₂.", "Given in base 101", "number"),
    ("The PM₂.₅ levels rose.", "PM2.5 levels", None),
    ("The PM2.5 levels rose.", "PM₂.₅ levels", None),
])
def test_a_retyped_power_does_not_verify(tmp_path, body, quote, cut):
    records = Records(tmp_path / "workspace")
    records.record(body)

    result = records.check(quote)

    assert (result["result"], result.get("cut")) == (("verified", None) if cut is None else ("quote_cut", cut))


def test_a_retyped_power_does_not_verify_in_the_section_a_quote_names(tmp_path):
    records = Records(tmp_path / "workspace")
    records.record("# Counts\n\nThere were 10⁶ cells.\n\n# Other\n\nThere were 106 cells.\n")

    assert records.check("106 cells", "Counts")["result"] == "quote_cut"
    assert records.check("106 cells", "Other")["result"] == "verified"


CLAIMS = load_script("raised_digits_claims", "_core_claims.py")


def findings(text: str, quote: str) -> list[str]:
    result = CLAIMS.check_claims({
        "schema_version": "evidence-check-claims-request/v1",
        "sources": [{"id": "s", "complete": True, "texts": [text]}],
        "claims": [{"id": "c", "text": "There were 106 cells.", "calculations": [],
                    "evidence": [{"source": "s", "quote": quote, "location": None, "absent_from": []}]}],
    })
    return [finding["code"] for finding in result["claims"][0]["findings"]]


def test_a_claim_of_the_retyped_number_is_a_problem():
    assert "quote_cuts_number" in findings("There were 10⁶ cells.", "106 cells")
    assert "number_not_found" in findings("There were 10⁶ cells.", "10⁶ cells")


def test_a_retyped_power_is_found_among_many_places():
    # After a few places the text is searched with a pattern, which knows nothing of raised digits.
    assert "quote_cuts_number" in findings("There were 10⁶ cells. " * 8, "106 cells")
    assert "quote_cuts_number" not in findings("There were 10⁶ cells. " * 8 + "Or 106 cells.", "106 cells")
    assert "quote_cuts_number" in findings("There were 106 cells. " * 8, "there  were 10⁶")
    assert "quote_cuts_number" not in findings("There were 106 cells. " * 8 + "Or 10⁶ cells.", "10⁶  cells")


PAGE = """<html><head><title>Cell counts</title></head><body>
<p>The culture held 10<sup>6</sup> cells of the strain after one day of growth at a constant temperature.</p>
<p>The level of CO<sub>2</sub> stayed the same for all of the samples that were taken in the study.</p>
<p>The counts were repeated three times by two people who did not know which sample they had in front of them.</p>
</body></html>"""


def build(tmp_path):
    target = initialize(tmp_path / "workspace")
    original = PAGE.encode("utf-8")
    path = target / "raw/web/counts.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(original)
    path.with_name(path.name + ".provenance.yml").write_text(yaml.safe_dump({
        "checksum": "sha256:" + hashlib.sha256(original).hexdigest(), "retrieved_by": "local_setup",
        "retrieved_at": datetime.now(timezone.utc).isoformat(), "source_type": "local_file", "license": "MIT"}))
    with contextlib.redirect_stdout(io.StringIO()):
        assert owner("source_inventory").main(["--project-root", str(target), "--format", "json", "--report"]) == 0
    rows = [json.loads(line) for line in (target / "sources/manifest.jsonl").read_text().splitlines()]
    return target, next(row for row in rows if row["kind"] == "html")


def normalize(target, *options) -> dict:
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
        assert owner("normalize_sources").main(["--project-root", str(target), "--format", "json", *options]) == 0
    return json.loads(output.getvalue())


def quote_result(target, source_id: str, quote: str) -> str:
    entry = {"claim": "A claim.", "source_id": source_id, "quote": quote, "form": "quote"}
    return VERIFY.verify_entry(target, VERIFY.load_config(target), entry)["result"]


def test_a_workspace_normalized_before_stays_valid_until_a_source_is_normalized_anew(tmp_path, monkeypatch):
    target, record = build(tmp_path)
    source_id = record["id"]
    # The record as the reader wrote it before it kept raised digits.
    with monkeypatch.context() as earlier:
        earlier.setattr(owner("normalize_sources")._raised_digits, "_shifted", lambda text, tag: text)
        normalize(target, "--source-id", source_id)
    path = next((target / "sources/normalized").glob("*.md"))
    before = path.read_bytes()
    assert b"106 cells of the strain" in before

    report = normalize(target, "--all")

    assert (report["summary"]["updated"], report["summary"]["created"]) == (0, 0)
    assert path.read_bytes() == before
    with Workspace.open(target) as workspace:
        assert workspace.normalize.verify([source_id])["overall_result"] == "verified"
    assert quote_result(target, source_id, "106 cells of the strain") == "verified"
    assert quote_result(target, source_id, "level of CO2") == "verified"
    # A quote does not repair what the record lost.
    assert quote_result(target, source_id, "10⁶ cells of the strain") == "quote_cut"

    normalize(target, "--source-id", source_id, "--force")

    assert "10⁶ cells of the strain" in path.read_text(encoding="utf-8")
    assert quote_result(target, source_id, "106 cells of the strain") == "quote_cut"
    assert quote_result(target, source_id, "10⁶ cells of the strain") == "verified"
    assert quote_result(target, source_id, "level of CO2") == "verified"
