"""The heading and page-marker patterns match what their plain forms match, in linear time."""

from __future__ import annotations

import itertools
import re
import subprocess
import sys
from pathlib import Path

from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
QUOTES = load_isolated_module_uncached("_heading_page_quotes", SCRIPTS / "_core_quotes.py")
RECORDS = load_isolated_module_uncached("_heading_page_records", SCRIPTS / "_core_records.py")

# The plain forms of the patterns: the reference for what matches, and where. They are quadratic on
# long runs of blanks, so they only ever see short strings here.
PAGE_ANCHOR = re.compile(r"(?im)^[ \t]*(?:<!--[ \t]*)?(?:page|p\.)[ \t]*[:#-]?[ \t]*(\d+)(?:[ \t]*-->)?[ \t\r]*$")
PAGE_HINT = re.compile(r"(?:page|p\.)[ \t]*[:#-]?[ \t]*(\d+)", re.IGNORECASE)
HEADING = re.compile(r"(?m)^(#{1,6})[ \t]+(.+?)[ \t]*$")
SECTION_HEADING = re.compile(r"^##[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)
ANY_HEADING = re.compile(r"^#{1,6}[ \t]+(?P<title>.+?)[ \t]*$", re.MULTILINE)


def _strings(tokens: tuple[str, ...], longest: int):
    for length in range(longest + 1):
        for parts in itertools.product(tokens, repeat=length):
            yield "".join(parts)


def _matches(pattern: re.Pattern[str], text: str) -> list[tuple]:
    return [(match.regs, match.groups()) for match in pattern.finditer(text)]


def _assert_same(pairs: list[tuple[re.Pattern[str], re.Pattern[str]]], texts) -> None:
    matched = [0] * len(pairs)
    for text in texts:
        for index, (plain, current) in enumerate(pairs):
            expected = _matches(plain, text)
            assert _matches(current, text) == expected, (current.pattern, text)
            matched[index] += bool(expected)
    assert all(matched), "a pattern matched nothing, so it was not compared"


def test_heading_patterns_match_as_their_plain_forms_do():
    pairs = [
        (HEADING, QUOTES._HEADING_RE),
        (SECTION_HEADING, RECORDS._SECTION_HEADING_RE),
        (ANY_HEADING, RECORDS._ANY_HEADING_RE),
    ]
    longer = (
        "#   ",
        "##   \n## \t\n## ",
        "####### seven\n###### six  \t\n",
        "## a  b \t c   \n##\ta\t\n",
        "## \r\n## a \r\n## a\x0bb \u2028 c\x0c \n## \u00a0 \n",
        "intro ## not\n  ## indented\n## Links ##  \n",
    )
    _assert_same(pairs, itertools.chain(_strings((" ", "\t", "\n", "\r", "#", "a"), 7), longer))


def test_page_marker_pattern_matches_as_its_plain_form_does():
    tokens = (" ", "\t", "\n", "\r", "#", "1", "page", "p.", ":", "-", "<!--", "-->", "a")
    assembled = (
        "".join(parts)
        for parts in itertools.product(
            ("", " \t"), ("", "<!--"), ("", "  "), ("page", "PaGe", "p.", "P.", "pag"), ("", "  "),
            ("", ":", "#", "-", "::"), ("", "  "), ("", "1", "12", "\u0663"), ("", "  "), ("", "-->", "->"),
            ("", "  "), ("", "\n", "\r\n", "x"),
        )
    )
    longer = ("page 1\n<!-- p. 2 -->  \ntext\nPage:\t3\n  page#4-->\n", "page " + "9" * 40 + " x\npage 5")
    _assert_same(
        [(PAGE_ANCHOR, QUOTES._PAGE_ANCHOR_RE)],
        itertools.chain(_strings(tokens, 4), assembled, longer),
    )


def test_page_location_is_read_as_the_plain_form_reads_it():
    tokens = (" ", "\t", "\n", "1", "page", "P.", ":", "#", "-", "a")
    read = 0
    for hint in _strings(tokens, 5):
        expected = PAGE_HINT.fullmatch(hint.strip())
        selected = QUOTES.page_anchor("", hint)
        if expected is None:
            assert selected is None, hint
        else:
            assert selected[1]["label"] == f"page {expected.group(1)}", hint
            read += 1
    assert read


def page(body: str, hint: str) -> tuple[str | None, str]:
    text, found = QUOTES.resolve_anchor({}, body, hint)
    return text, f"{found['type']} {found['status']}"


def test_a_heading_that_is_the_name_of_a_page_marks_it_where_no_line_does():
    body = "# Report\n## Page 1\none\n### Results\nmore\n# Annex\nof one\n## p. 2\ntwo\n## Page 30\nthirty\n"
    assert page(body, "page 1") == ("\none\n### Results\nmore\n# Annex\nof one\n", "page matched")
    assert page(body, "P. 2") == page(body, "page: 2") == ("\ntwo\n", "page matched")
    assert page(body, "page 30") == ("\nthirty\n", "page matched")
    assert page(body, "page 3") == (None, "page not_found")  # "Page 30" is another one
    assert page("## Page 3 of 9\nx\n## On page 3\nx\n## 3\nx\n", "page 3") == (None, "page not_found")
    assert page("## Page 3\nx\n# PAGE: 3\ny\n", "page 3") == (None, "page ambiguous")
    # With its # the hint names a section, which a heading of its level or a higher one ends.
    assert page(body, "## Page 1") == ("## Page 1\none\n### Results\nmore\n", "section matched")


def test_a_line_that_marks_a_page_comes_before_a_heading_with_its_name():
    body = "Page 3\nthree\n## Page 3\nabout page three\n## Page 5\nabout page five\nPage 4\nfour\n"
    assert page(body, "page 3") == ("\nthree\n## Page 3\nabout page three\n## Page 5\nabout page five\n", "page matched")
    assert page(body, "page 5") == ("\nabout page five\n", "page matched")  # up to the next marker of either kind
    assert page("Page 3\nx\nPage 3\ny\n## Page 3\nz\n", "page 3") == (None, "page ambiguous")


def test_a_carriage_return_belongs_to_the_end_of_its_line():
    body = "Page 1\nThe inter-\nnational treaty.\n<!-- page: 2 -->\nwell- \n known\n## Annex\nmore\n"
    windows = body.replace("\n", "\r\n")
    for hint in ("page 1", "page 2", "Annex", "page 3"):
        text, found = page(body, hint)
        other, status = page(windows, hint)
        assert (other and other.replace("\r\n", "\n"), status) == (text, found), hint
    for joined in (False, True):
        assert QUOTES.normalize_quote_text(windows, dehyphenate_line_breaks=joined) == QUOTES.normalize_quote_text(
            body, dehyphenate_line_breaks=joined
        )
    for quote in ("international treaty", "inter-national treaty", "well-known", "wellknown"):
        verdict = QUOTES.verify_quote({}, windows, quote, None)
        assert verdict == QUOTES.verify_quote({}, body, quote, None) and verdict["result"] == "verified", quote


# Run in a child process, so that a pattern that has become quadratic fails at the timeout instead of
# holding the suite: with this many blanks it would run for the better part of an hour or more.
LONG_BLANKS = r"""
import sys
sys.path.insert(0, sys.argv[1])
import _core_quotes as quotes
import _core_records as records

blanks = " \t" * 500_000
returns = "\r" * 1_000_000
for body, hint in (
    ("page 1" + returns + "x\npage 1\nfound", "page 1"),
    ("a-" + returns + "x\npage 1\nfound", "page 1"),
    ("page" + blanks + "x\npage 1\nfound", "page 1"),
    ("page 1\nfound", "page" + blanks + "x"),
    ("# a" + blanks + "b\n# Results\nfound", "Results"),
    ("# Results\nfound", "a" + blanks + "Results"),
):
    quotes.verify_quote({}, body, "found", hint)

record = (
    "---\nparse_warnings: [seen]\nrendered_coverage:\n  total_values: 1\n  rendered_values: 1\n  ratio: 1\n"
    "  sections: [{heading: Absent, total: 1, rendered: 1}]\n---\n"
    "## a" + blanks + "b\n### a" + blanks + "b\n## Parse Warnings\nseen\n"
)
assert records.validate_normalized_record(record, usage_configured=False)
print("done")
"""


def test_long_runs_of_blanks_are_checked_in_bounded_time():
    completed = subprocess.run(
        [sys.executable, "-c", LONG_BLANKS, str(SCRIPTS)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "done\n"


def test_a_heading_whose_folded_text_is_empty_matches_no_hint():
    for line in ("#  ", "## \t", "# \r", "# \u00a0", "# \u00ad", "# \u3000", "#" + " \t" * 200):
        body = f"{line}\nbody\n"
        assert QUOTES._HEADING_RE.search(body), repr(line)
        text, anchor = QUOTES.section_anchor(body, "anything")
        assert (text, anchor["status"], anchor["label"]) == (None, "not_found", "anything"), repr(line)
