"""The workspace commands report what the checks on claims find, and decide nothing on it."""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

import pytest
import yaml

import evidence_wiki
from tests import test_evidence_assessments as assessments
from tests import test_publication_readiness as fixtures
from tests._assessment_fixture import QUESTION as ASSESSED_QUESTION
from tests._script_loader import load_isolated_module, load_script
from tests.test_strict_evidence import QUESTION, review, save_claims
from tests.test_strict_evidence import host as host

assessment_host = assessments.host  # the fixture of a workspace with usage authority
SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
VERIFY = load_script("claim_findings_verify_quotes", "verify_quotes.py")
CONTROLLER = load_script("claim_findings_controller", "orchestration_controller.py")
READINESS = load_isolated_module("claim_findings_readiness", SCRIPTS / "publication_readiness.py")

BODY = """# Findings

The mean rise was 2.4 degrees across the region.

There is no evidence that coffee causes cancer in healthy adults.

Sales grew by 12 percent in the year.
"""
RISE = "The mean rise was 2.4 degrees across the region."
SALES = "Sales grew by 12 percent in the year."


def quoted(claim: str, quote: str, source_id: str = "web:a", **extra) -> dict:
    return {"claim": claim, "source_id": source_id, "quote": quote, **extra}


def anchored(claim: str, source_id: str = "web:a") -> dict:
    return {"claim": claim, "source_id": source_id, "anchor": {"pointer": "rise", "expected": "24"}}


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "wiki" / "questions").mkdir(parents=True)
        (root / "sources" / "normalized").mkdir(parents=True)
        (root / "research.yml").write_text("project:\n  name: Claim Findings\n", encoding="utf-8")
        self.record("a", BODY, title="Climate note about 3 cities")

    def record(self, name: str, body: str, *, title: str = "A record", **frontmatter) -> None:
        metadata = {"type": "normalized_source", "source_id": f"web:{name}", "title": title, **frontmatter}
        (self.root / "sources" / "normalized" / f"web--{name}.md").write_text(
            "---\n" + yaml.safe_dump(metadata, sort_keys=False) + f"---\n\n{body}", encoding="utf-8"
        )

    def question(self, grounding: list[dict], slug: str = "q") -> None:
        page = {"type": "question", "status": "answered", "question": "What?", "grounding": grounding}
        (self.root / "wiki" / "questions" / f"{slug}.md").write_text(
            "---\n" + yaml.safe_dump(page, sort_keys=False) + "---\n\n# Question\n", encoding="utf-8"
        )

    def verify(self, *extra: str, slugs: tuple[str, ...] = ("q",)) -> tuple[int, str]:
        stdout = io.StringIO()
        arguments = [part for slug in slugs for part in ("--slug", slug)]
        with contextlib.redirect_stdout(stdout):
            code = VERIFY.main(["--project-root", str(self.root), *arguments, *extra])
        return code, stdout.getvalue()

    def report(self, grounding: list[dict]) -> tuple[int, dict]:
        self.question(grounding)
        code, output = self.verify()
        return code, json.loads(output)


@pytest.fixture
def workspace(tmp_path):
    return Workspace(tmp_path / "workspace")


def rows(report: dict) -> dict[str, dict]:
    return {row["claim"]: row for question in report["claim_checks"]["questions"] for row in question["claims"]}


def codes(row: dict) -> list[str]:
    return [finding["code"] for finding in row["findings"]]


@pytest.mark.parametrize(("claim", "quote", "code", "level", "place"), [
    ("The mean rise was 24 degrees.", RISE, "number_not_found", "problem", "/claim"),
    ("Coffee causes cancer.", "coffee causes cancer in healthy adults", "quote_follows_negation", "unclear",
     "/grounding/0/quote"),
])
def test_a_finding_is_reported_and_the_verdict_stays(workspace, claim, quote, code, level, place):
    exit_code, report = workspace.report([quoted(claim, quote)])

    assert (exit_code, report["overall_result"]) == (0, "verified")
    assert report["questions"][0]["all_verified"] is True
    assert report["questions"][0]["grounding"][0]["result"] == "verified"
    finding = next(item for item in rows(report)[claim]["findings"] if item["code"] == code)
    assert (finding["level"], finding["place"]["path"]) == (level, place)
    assert finding["message"] and finding["next_step"]
    checks = report["claim_checks"]
    assert checks["blocking"] == ["quote_cuts_number", "quote_cuts_word"]
    assert "One kind of finding blocks" in checks["notice"]
    assert checks["counts"][level] >= 1


def test_a_cut_quote_is_the_finding_on_which_the_verdict_depends(workspace):
    claim = "The rise was 4 degrees."

    exit_code, report = workspace.report([quoted(claim, "4 degrees across the region")])

    assert (exit_code, report["overall_result"]) == (1, "not_verified")
    assert report["questions"][0]["grounding"][0]["result"] == "quote_cut"
    finding = next(item for item in rows(report)[claim]["findings"] if item["code"] == "quote_cuts_number")
    assert (finding["level"], finding["place"]["path"]) == ("problem", "/grounding/0/quote")
    assert finding["code"] in report["claim_checks"]["blocking"]


def test_a_correct_claim_has_no_finding(workspace):
    exit_code, report = workspace.report([quoted("The mean rise was 2.4 degrees.", RISE)])

    assert exit_code == 0
    assert report["claim_checks"]["counts"] == {
        "claims": 1, "checked": 1, "partly_checked": 0, "not_checked": 0, "problem": 0, "unclear": 0, "note": 0,
        "questions_not_checked": 0,
    }
    assert report["claim_checks"]["questions"] == []


def test_entries_with_one_claim_text_are_one_claim_with_several_pieces_of_evidence(workspace):
    claim = "The rise was 2.4 degrees and sales grew by 12 percent."
    _, together = workspace.report([quoted(claim, RISE), quoted(claim, SALES)])
    assert together["claim_checks"]["counts"]["claims"] == 1
    assert together["claim_checks"]["questions"] == []

    _, alone = workspace.report([quoted(claim, RISE)])
    assert codes(rows(alone)[claim]) == ["number_only_in_source"]


def test_an_anchor_entry_is_said_to_be_unchecked(workspace):
    exit_code, report = workspace.report(
        [anchored("Anchored 24."), anchored("Both 24 degrees."), quoted("Both 24 degrees.", "4 degrees across")]
    )

    assert exit_code == 1  # the record has no structured view, so the anchors do not verify, as before
    found = rows(report)
    assert found["Anchored 24."]["status"] == "not_checked"
    assert [reason["code"] for reason in found["Anchored 24."]["reasons"]] == ["anchor_evidence"]
    both = found["Both 24 degrees."]
    assert (both["status"], both["grounding"]) == ("partly_checked", [1, 2])
    assert [reason["code"] for reason in both["reasons"]] == ["anchored_numbers"]
    # The quote is judged; the number may be the anchored value, so nothing is said about it.
    assert codes(both) == ["quote_cuts_number"]
    assert both["findings"][0]["place"]["path"] == "/grounding/2/quote"


def test_a_missing_record_leaves_its_claims_unchecked_and_no_others(workspace):
    exit_code, report = workspace.report([quoted("Gone.", "anything", "web:gone"), quoted("Rise 24.", RISE)])

    assert (exit_code, report["overall_result"]) == (1, "not_verified")
    found = rows(report)
    assert found["Gone."]["status"] == "not_checked"
    assert found["Gone."]["reasons"] == [{
        "code": "source_not_normalized",
        "message": "A quoted source has no normalized record.",
        "source_id": "web:gone",
    }]
    assert codes(found["Rise 24."]) == ["number_not_found"]


@pytest.mark.parametrize("over_the_limit", ["source", "evidence", "claim_text"])
def test_a_limit_of_the_check_leaves_only_that_claim_unchecked(workspace, over_the_limit):
    workspace.record("big", "One needle stands here.\n\n" + "plain words " * 400_000)
    entries = {
        "source": [quoted("Big.", "One needle stands here.", "web:big")],
        "evidence": [quoted("Many.", RISE) for _ in range(17)],
        "claim_text": [quoted("long " * 1000, RISE)],
    }[over_the_limit]

    exit_code, report = workspace.report([*entries, quoted("Rise 24.", RISE)])

    assert (exit_code, report["overall_result"]) == (0, "verified")
    found = rows(report)
    unchecked = found[entries[0]["claim"].strip()]
    assert unchecked["status"] == "not_checked"
    assert unchecked["reasons"][0]["code"] in {"too_long", "too_many", "too_much_text"}
    assert "limit" in unchecked["reasons"][0]["message"]
    assert codes(found["Rise 24."]) == ["number_not_found"]


def test_an_empty_grounding_has_no_claims(workspace):
    exit_code, report = workspace.report([])

    assert (exit_code, report["overall_result"]) == (1, "not_verified")
    assert report["claim_checks"]["counts"]["claims"] == 0
    assert report["claim_checks"]["questions"] == []


def test_the_title_counts_as_the_quote_check_counts_it(workspace):
    in_title = quoted("A note on 3 cities.", "Climate note about 3 cities", location_hint="title")
    not_in_body = quoted("Cities.", "Climate note about 3 cities")
    moved = quoted("Rise.", RISE, location_hint="title")

    _, report = workspace.report([in_title, not_in_body, moved])

    assert [entry["result"] for entry in report["questions"][0]["grounding"]] == [
        "verified", "quote_not_found", "quote_not_at_anchor",
    ]
    found = rows(report)
    assert "A note on 3 cities." not in found
    assert codes(found["Cities."]) == ["quote_not_found"]
    assert codes(found["Rise."]) == ["quote_not_at_location"]


def test_a_title_named_by_one_question_changes_nothing_in_another(workspace):
    workspace.question([quoted("It covers 3 cities.", RISE)], "plain")
    workspace.question([quoted("A note on 3 cities.", "Climate note about 3 cities", location_hint="title")], "titled")

    alone = json.loads(workspace.verify(slugs=("plain",))[1])
    together = json.loads(workspace.verify(slugs=("titled", "plain"))[1])

    assert rows(alone)["It covers 3 cities."] == rows(together)["It covers 3 cities."]


def test_the_same_input_gives_the_same_findings_and_the_text_report_says_they_do_not_block(workspace):
    workspace.question([quoted("Rise 24.", RISE), anchored("Anchored.")])

    first, second = (json.loads(workspace.verify()[1])["claim_checks"] for _ in range(2))
    _, text = workspace.verify("--format", "text")

    assert first == second
    assert "Claim findings (only a cut number or word blocks, through the quote check)" in text
    assert "problem number_not_found at /claim" in text
    assert "not checked (anchor_evidence)" in text


def test_an_unreadable_record_and_a_fault_of_the_check_end_nothing(workspace):
    findings = VERIFY.load_sibling_module("_claim_findings")

    def unreadable(source_id):
        raise OSError("unreadable")

    block = findings.grounding_report([("q", [{**quoted("Rise 24.", RISE), "form": "quote"}], None)], unreadable)
    assert block["questions"][0]["claims"][0]["reasons"][0]["code"] == "record_unreadable"

    with mock.patch.object(findings._core_claims, "check_claims", side_effect=RuntimeError("fault")):
        block = findings.grounding_report(
            [("q", [{**quoted("Rise 24.", RISE), "form": "quote"}], None)], lambda source_id: ({}, BODY)
        )
    assert block["counts"]["not_checked"] == 1
    assert block["questions"][0]["claims"][0]["reasons"][0]["code"] == "check_failed"


@pytest.mark.parametrize("incomplete", [
    {"status": "partial"},
    {"status": "stubbed"},
    {"needs_ocr": True},
    {"rendered_coverage": {"total_values": 100, "rendered_values": 40}},
    {"parse_warnings": ["raw/a.html: HTML file exceeds 2097152 bytes; extraction truncated"]},
    {"parse_warnings": ["a.pdf: pypdf left out page content it could not read; the text may be incomplete on page(s) 2"]},
    {"extraction_method": "table_text"},
])
def test_what_an_incomplete_record_does_not_hold_is_unclear_and_no_problem(workspace, incomplete):
    workspace.record("a", BODY, **incomplete)

    _, report = workspace.report([quoted("The rise was 19.27 degrees.", RISE), quoted("Gone.", "not in the record at all")])

    found = rows(report)
    assert codes(found["The rise was 19.27 degrees."]) == ["number_not_in_given_part"]
    assert codes(found["Gone."]) == ["quote_not_in_given_part"]
    assert report["claim_checks"]["counts"]["problem"] == 0


@pytest.mark.parametrize(("shown", "cell", "code"), [
    (2, "1400", "number_not_found"),
    (1, "1400", "number_not_in_given_part"),
    (2, "14\u2026", "number_not_in_given_part"),
])
def test_a_table_record_is_whole_only_if_it_shows_every_row_and_cell(workspace, shown, cell, code):
    table = f"Data rows: 2\n\nSample rows (first {shown}):\n\n| Year | Sales |\n| 2024 | {cell} |\n"
    workspace.record("a", table, extraction_method="table_text")

    _, report = workspace.report([quoted("Sales were 1,999 in 2024.", f"| 2024 | {cell} |")])

    assert code in codes(rows(report)["Sales were 1,999 in 2024."])


def test_a_latex_record_without_an_abstract_is_complete(workspace):
    workspace.record("a", RISE + "\n", status="partial", extraction_method="latex")
    _, report = workspace.report([quoted("Rise 24.", RISE)])
    assert codes(rows(report)["Rise 24."]) == ["number_not_found"]

    workspace.record("a", RISE + "\n", status="partial", extraction_method="latex",
                     parse_warnings=["include file not found: part2.tex"])
    _, report = workspace.report([quoted("Rise 24.", RISE)])
    assert codes(rows(report)["Rise 24."]) == ["number_not_in_given_part"]


@pytest.mark.parametrize(("title", "hint", "head"), [("Page 2", "page 2", "Page 2"), ("# Results", "Results", "# Results")])
def test_a_title_that_looks_like_a_marker_moves_no_location(workspace, title, hint, head):
    workspace.record("a", f"Page 1\nIntroduction.\n\n{head}\n{RISE}\n", title=title)

    _, report = workspace.report([quoted("Rise 2.4.", RISE, location_hint=hint), quoted("Rise.", "Introduction.", location_hint=hint)])

    assert [entry["result"] for entry in report["questions"][0]["grounding"]] == ["verified", "quote_not_at_anchor"]
    found = rows(report)
    assert "Rise 2.4." not in found
    assert codes(found["Rise."])[0] == "quote_not_at_location"


def test_a_number_in_the_title_is_found_and_a_quote_is_still_looked_for_in_the_body(workspace):
    workspace.record("a", "Revenue grew by 12 percent over the year.\n", title="Annual report 2023")
    quote = "Revenue grew by 12 percent over the year."

    _, report = workspace.report([
        quoted("In 2023 revenue grew by 12 percent.", quote),
        quoted("It is a report.", "Annual report 2023"),
    ])

    assert [entry["result"] for entry in report["questions"][0]["grounding"]] == ["verified", "quote_not_found"]
    found = rows(report)
    assert codes(found["In 2023 revenue grew by 12 percent."]) == ["number_only_in_source"]
    assert found["In 2023 revenue grew by 12 percent."]["findings"][0]["seen"]["text_index"] == 1
    assert codes(found["It is a report."]) == ["quote_not_found"]


def test_a_quote_that_the_body_and_the_title_both_hold_is_judged_in_the_body(workspace):
    workspace.record("a", "Prices: 4 degrees across the region were 2.4 degrees.\n", title="4 degrees across")

    _, report = workspace.report([quoted("Across.", "4 degrees across")])
    assert "Across." not in rows(report)

    workspace.record("a", "It was 2.4 degrees across the region.\n", title="4 degrees across")
    _, report = workspace.report([quoted("Across.", "4 degrees across")])
    assert codes(rows(report)["Across."]) == ["quote_cuts_number"]


@pytest.mark.parametrize("other", [
    "The rise was 2.4 degrees  and sales grew by 12 percent.",
    "The rise was 2.4 degrees\nand sales grew by 12 percent.",
])
def test_claim_texts_that_differ_in_blanks_are_one_claim(workspace, other):
    claim = "The rise was 2.4 degrees and sales grew by 12 percent."

    _, report = workspace.report([quoted(claim, RISE), quoted(other, SALES)])

    assert report["claim_checks"]["counts"]["claims"] == 1
    assert report["claim_checks"]["questions"] == []


def test_a_report_without_findings_says_what_was_not_checked(workspace):
    workspace.question([quoted("The mean rise was 2.4 degrees.", RISE), quoted("Twelve percent more.", SALES)])
    checks = json.loads(workspace.verify()[1])["claim_checks"]

    assert checks["questions"] == []
    assert checks["not_checked_counts"]["meaning"] == 2
    assert checks["not_checked_counts"]["negation_in_other_languages"] == 2
    assert checks["not_checked_counts"]["numbers_in_words"] == 1
    assert "Not checked, by number of claims: " in workspace.verify("--format", "text")[1]

    _, report = workspace.report([quoted("Rise 24.", RISE), anchored("Both 5."), quoted("Both 5.", SALES)])
    found = rows(report)
    assert "meaning" in found["Rise 24."]["not_checked"]
    assert "numbers" in found["Both 5."]["not_checked"]


@pytest.mark.parametrize("where", ["record", "manifest", "workspace", "nowhere"])
def test_a_text_of_a_restricted_source_is_not_shown(workspace, where):
    workspace.record(
        "a", "Total cost was 1,987,654 euros. The plan was approved.\n",
        **({"export_eligible": False} if where == "record" else {}),
    )
    if where == "manifest":
        (workspace.root / "sources" / "manifest.jsonl").write_text(
            json.dumps({"id": "web:a", "retrieval_eligible": False}) + "\n", encoding="utf-8"
        )
    if where == "workspace":
        (workspace.root / "research.yml").write_text("evidence_usage:\n  state_id: usage\n", encoding="utf-8")

    _, report = workspace.report([quoted("The plan, about 2 million euros, was approved.", "The plan was approved.")])

    finding = next(
        item for item in rows(report)["The plan, about 2 million euros, was approved."]["findings"]
        if item["code"] == "number_rounded"
    )
    assert finding["seen"]["source"] == "web:a" and finding["seen"]["start"] is not None
    assert (finding["seen"]["text"] is None) == (where != "nowhere")
    assert ("1,987,654" in json.dumps(report)) == (where == "nowhere")


def test_a_record_that_is_not_utf8_ends_the_command_as_the_quote_check_does(workspace):
    (workspace.root / "sources" / "normalized" / "web--a.md").write_bytes(b"\xff\xfe\x00")
    workspace.question([quoted("Rise.", RISE)])

    with pytest.raises(UnicodeDecodeError):
        workspace.verify()


def requests_of(workspace, questions: dict[str, list[dict]]) -> tuple[list[tuple[int, int]], dict]:
    """The claims and sources of every request a run makes, and its block."""
    for slug, grounding in questions.items():
        workspace.question(grounding, slug)
    core = VERIFY.load_sibling_module("_claim_findings")._core_claims
    check, made = core.check_claims, []

    def counting(request):
        made.append((len(request["claims"]), len(request["sources"])))
        return check(request)

    with mock.patch.object(core, "check_claims", side_effect=counting):
        report = json.loads(workspace.verify(slugs=tuple(questions))[1])
    return made, report["claim_checks"]


def test_claims_on_different_sources_share_requests_within_the_limits(workspace):
    for name in "bcd":
        workspace.record(name, f"Record {name} says one thing.\n")
    pairs = list(itertools.combinations("bcd", 2))
    questions = {
        f"q{index}": [quoted(f"Pair {index}.", f"Record {name} says one thing.", f"web:{name}") for name in pair]
        for index, pair in enumerate(pairs)
    }

    made, checks = requests_of(workspace, questions)

    assert made == [(3, 3)]
    assert checks["counts"]["checked"] == 3


def test_more_numbers_than_one_request_takes_are_spread_without_a_refusal(workspace):
    grounding = [quoted(f"In {2000 + index % 20} it was {index} of 5 things.", RISE) for index in range(400)]

    made, checks = requests_of(workspace, {"q": grounding})

    assert 2 <= len(made) <= 3 and sum(claims for claims, _ in made) == 400
    assert checks["counts"]["checked"] == 400


def test_the_controller_keeps_the_quote_report_without_findings(workspace):
    workspace.question([quoted("Rise 24.", RISE)])

    kept = VERIFY.build_report(workspace.root.resolve(), Namespace(slug=["q"]))

    assert "claim_checks" not in kept
    assert list(kept) == list(CONTROLLER.empty_quote_verification_report())


def test_findings_do_not_make_a_workers_readiness_report_differ():
    recomputed = {"schema_version": "1.1", "generated_at": "now", "verdict": "ship"}
    worker = {**recomputed, "generated_at": "before", "claim_checks": {"counts": {"problem": 1}}}

    compare = CONTROLLER.verification_semantic_value

    assert compare("publication-readiness.json", worker, {}) == compare("publication-readiness.json", recomputed, {})


def test_an_assessment_holds_no_findings_and_many_claims_fit_it(assessment_host):
    page = assessment_host.root / f"wiki/questions/{ASSESSED_QUESTION}.md"
    _, front, body = page.read_text().split("---", 2)
    frontmatter = yaml.safe_load(front)
    entry = frontmatter["grounding"][0]
    frontmatter["grounding"] = [
        {**entry, "claim": f"The product spec is vendor-controlled in 24 parts, case {chr(97 + index // 26)}{chr(97 + index % 26)}."}
        for index in range(676)
    ] + [
        {**entry, "claim": f"The product spec is vendor-controlled in 24 parts, other {chr(97 + index // 26)}{chr(97 + index % 26)}."}
        for index in range(224)
    ]
    page.write_text("---\n" + yaml.safe_dump(frontmatter, sort_keys=False) + "---" + body)

    with evidence_wiki.Workspace.open(assessment_host.root) as workspace:
        prepared = workspace.assessments.prepare(assessment_host.request())["assessment"]
        assessments.issue(assessment_host, workspace)

    assert prepared["publication"]["verdict"] == "ship"
    assert "claim_checks" not in prepared["publication"]["readiness"]


class PublicationClaimFindingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        helper = fixtures.PublicationReadinessTests()
        self.root = helper.init_workspace(Path(temporary.name)).resolve()
        helper.write_ship_ready_vendor_fixture(self.root)

    def run_readiness(self) -> tuple[int, dict]:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = READINESS.main(["--project-root", str(self.root)])
        return code, json.loads(stdout.getvalue())

    def test_findings_are_shown_and_verdict_reasons_and_exit_code_stay(self):
        page = self.root / "wiki" / "questions" / "vendor-product-spec.md"
        text = page.read_text(encoding="utf-8")
        page.write_text(
            text.replace("claim: The product spec is vendor-controlled.", "claim: The spec has 24 vendor controls."),
            encoding="utf-8",
        )

        code, document = self.run_readiness()
        with mock.patch.object(READINESS, "export_claim_checks", return_value=None):
            code_without, without = self.run_readiness()

        self.assertEqual((0, "ship"), (code, document["verdict"]))
        self.assertEqual("1.1", document["schema_version"])
        self.assertEqual(code_without, code)
        for key in ("verdict", "reasons", "verdict_reasons", "lint_summary", "export_summary"):
            self.assertEqual(without[key], document[key], key)
        checks = document["claim_checks"]
        self.assertEqual(["quote_cuts_number", "quote_cuts_word"], checks["blocking"])
        self.assertEqual(1, checks["counts"]["problem"])
        self.assertEqual("vendor-product-spec", checks["questions"][0]["slug"])
        self.assertEqual(["number_not_found"], codes(checks["questions"][0]["claims"][0]))
        # No record that is signed, hashed, compared or bounded gets them.
        selected = READINESS.run_selected_publication(self.root, ["vendor-product-spec"])
        self.assertNotIn("claim_checks", selected["readiness"])
        self.assertNotIn("claim_checks", READINESS.build_readiness_document(self.root))
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            READINESS.main(["--project-root", str(self.root), "bundle", "--run-id", "run-1"])
        self.assertNotIn("claim_checks", stdout.getvalue())
        self.assertNotIn("claim_checks", (self.root / "runs/run-1/evaluation/publication-readiness.json").read_text())

    def test_a_record_with_broken_frontmatter_is_named_as_the_reason(self):
        record = next((self.root / "sources" / "normalized").glob("web--vendor*.md"))
        record.write_text("---\ntitle: [\n---\nVendor-controlled product specification.\n", encoding="utf-8")

        _, document = self.run_readiness()

        checks = document["claim_checks"]
        self.assertEqual(1, checks["counts"]["questions_not_checked"])
        self.assertEqual(("vendor-product-spec", "record_unreadable"),
                         (checks["questions"][0]["slug"], checks["questions"][0]["reason"]["code"]))

    def test_rows_beyond_the_bound_are_counted_and_left_out(self):
        with mock.patch.object(READINESS, "CLAIM_CHECK_BYTES", 0):
            page = self.root / "wiki" / "questions" / "vendor-product-spec.md"
            text = page.read_text(encoding="utf-8")
            page.write_text(text.replace("vendor-controlled.\n", "vendor-controlled 24.\n"), encoding="utf-8")
            code, document = self.run_readiness()

        self.assertEqual((0, "ship"), (code, document["verdict"]))
        checks = document["claim_checks"]
        self.assertEqual((1, 1, []), (checks["counts"]["problem"], checks["omitted_claims"], checks["questions"]))


def strict_readiness(root: Path) -> tuple[int, dict]:
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = READINESS.main(["--project-root", str(root)])
    return code, json.loads(stdout.getvalue())


def decided(document: dict) -> dict:
    """The strict publication without the moment at which it was made."""
    return {key: value for key, value in document["strict_evidence"].items() if key != "evaluated_at"}


def test_strict_findings_stand_beside_the_publication_and_hold_no_text(host):
    claim = host.claims["claims"][0]
    claim["text"] = "The product specification is vendor-controlled in 24 places."
    save_claims(host)
    review(host)
    findings = READINESS.load_sibling_module("_claim_findings")

    code, document = strict_readiness(host.root)
    with mock.patch.object(findings, "beside_strict_publication", return_value=None):
        code_without, without = strict_readiness(host.root)

    assert (code, document["verdict"]) == (code_without, without["verdict"]) == (0, "ship")
    assert document["reasons"] == without["reasons"]
    assert decided(document) == decided(without)
    checks = document["claim_checks"]
    assert checks["blocking"] == ["quote_cuts_number", "quote_cuts_word"]
    assert checks["counts"]["problem"] == 1
    assert checks["questions"][0]["slug"] == QUESTION
    row = checks["questions"][0]["claims"][0]
    assert (row["claim_id"], codes(row)) == (claim["id"], ["number_not_found"])
    assert set(row["findings"][0]["place"]) == {"path", "start", "end"}
    shown = json.dumps(checks)
    assert claim["text"] not in shown
    assert claim["evidence"][0]["quote"] not in shown


def test_strict_findings_of_an_unaccepted_claim_hold_no_text(host):
    host.claims["claims"][0]["text"] = "An unreleased sentence about 24 places."
    save_claims(host)

    code, document = strict_readiness(host.root)

    assert (code, document["verdict"]) == (1, "blocked_on_sources")
    assert "unreleased sentence" not in json.dumps(document)
    assert document["claim_checks"]["counts"]["problem"] == 1
