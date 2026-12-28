"""A claim whose quote fails the quote check is repaired or abandoned before a review is paid for.

A session refuses a draft with such a quote when it admits it. The claims here hold one all the same, as claims
do that were admitted before a check became stricter: the file is changed behind the admitted draft.
"""

import json
from types import SimpleNamespace

import pytest
import yaml

from evidence_wiki import execution_session as native
from tests.test_unaccepted_source_review import drive

# The only source of the reference session says "Measured solar reflectance was 0.74."
CUT = "Measured solar reflectance was 0.7"


def claims_file(root):
    policy = yaml.safe_load((root / "research.yml").read_text())["strict_evidence"]
    return root / policy["claims_path"]


def misquote(quote, *, claim=0, **changes):
    """Give an admitted claim another quote."""
    def change(root):
        path = claims_file(root)
        document = json.loads(path.read_text())
        document["claims"][claim].update(changes)
        document["claims"][claim]["evidence"][0]["quote"] = quote
        path.write_text(json.dumps(document))

    return change


def test_a_worker_is_told_which_quote_failed_and_repairs_it_before_the_review(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "None", admitted=misquote(CUT))

    assert run.final["outcome"] == "accepted", run.final
    assert run.purposes == ["generate", "repair", "evaluate"]
    repair = run.attempts[1]["attempt"]["input"]
    failed = {"claim_id": "observation", "evidence_index": 0, "source_id": repair["sources"][0]["source_id"],
        "result": "quote_cut", "cut": "number", "quote": CUT}
    assert repair["defects"] == [
        {"code": "strict_grounding_failed", "claim_ids": ["observation"], "failed_evidence": [failed]}]
    # Whoever drafts is told how to quote, so that a draft is not refused for a cut.
    for attempt in run.attempts[:2]:
        assert native.QUOTE_WHOLE in attempt["attempt"]["input"]["instructions"]
    assert native.QUOTE_WHOLE not in run.attempts[2]["attempt"]["input"].get("instructions", "")


def test_where_disagreement_is_resolved_the_repair_is_told_the_quote_and_no_review_is_paid(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch, "None", admitted=misquote("Measured solar reflectance was high."),
        role_isolation=True, repair=True, disagreement=True)

    assert run.purposes[:2] == ["generate", "repair"], run.final
    evidence = run.attempts[1]["attempt"]["input"]["repair_scope"]["defect_evidence"]
    assert evidence["first_pass_criteria"] == [] and evidence["native_failures"] == ["strict_grounding_failed"]
    assert [row["result"] for row in evidence["grounding"]["failed_evidence"]] == ["quote_not_found"]


def test_a_misquoted_question_costs_nothing_more_and_keeps_the_other_answer(tmp_path, monkeypatch):
    gap = ("gap=json.loads(json.dumps(output['proposal']['inventory']['claims'][0])); "
        "gap.update(id='gap',question_slug='refinement'); "
        "output['proposal']['inventory']['claims'].append(gap)")
    run = drive(tmp_path, monkeypatch, gap, admitted=misquote(CUT, claim=1), derived_partial=True, allow_partial=True)

    assert run.purposes == ["generate", "evaluate"]
    assert run.attempts[1]["claim_id"] == "observation"
    assert run.questions["q"] == "answered" and run.questions["refinement"] != "answered"


def test_a_draft_that_cuts_its_quote_is_refused_before_any_review(tmp_path, monkeypatch):
    run = drive(tmp_path, monkeypatch,
        f"output['proposal']['inventory']['claims'][0]['evidence'][0].update(quote={CUT!r})")

    assert (run.final["outcome"], run.purposes) == ("abstained", ["generate"]), run.final


def test_a_grounding_defect_names_no_quote_of_a_source_the_worker_was_not_given(monkeypatch):
    from evidence_wiki import execution_continuations as continuations

    class Verifier:
        RESULT_VERIFIED, VerifyQuotesError = "verified", RuntimeError
        EvidenceCache = staticmethod(dict)

        def grounding_entries(self, frontmatter, slug):
            return frontmatter["grounding"]

        def verify_entry(self, root, config, entry, cache):
            return {"result": "quote_not_found"}

    class Strict:
        configuration = staticmethod(lambda root: {})
        grounding_entry = staticmethod(lambda claim, evidence: evidence)

    monkeypatch.setattr(continuations, "owner", lambda name: Verifier() if name == "verify_quotes" else Strict())
    long = "x" * continuations.NAMED_QUOTE_CHARACTERS
    claim = {"id": "c", "question_slug": "q", "evidence": [
        {"source_id": "web:hidden", "quote": "secret"}, {"source_id": "web:a", "quote": long},
        {"source_id": "web:a", "quote": "one more"}]}

    defect = continuations.grounding_defect(type("Session", (), {"root": "."})(), [claim], ["web:a"])

    assert [(row["evidence_index"], row.get("quote")) for row in defect["failed_evidence"]] == [(1, long), (2, None)]


@pytest.mark.parametrize(("reasons", "qualification", "fixable", "codes"), [
    (["strict_grounding_failed"], "supported", None, ["strict_grounding_failed"]),
    (["strict_grounding_failed"], "insufficient_evidence", None, []),
    (["strict_grounding_failed"], "contested", None, []),
    (["strict_coverage_required", "strict_grounding_failed"], "supported", True,
     ["strict_coverage_required", "strict_grounding_failed"]),
    # Another quote helps no claim that coverage rules out for good.
    (["strict_coverage_required", "strict_grounding_failed"], "supported", False, []),
])
def test_a_repair_is_asked_for_only_where_another_quote_can_help(monkeypatch, reasons, qualification, fixable, codes):
    from evidence_wiki import execution_continuations as continuations

    monkeypatch.setattr(continuations, "coverage_state",
        lambda session, slug: {"coverage_verdict": "blocked", "failed_facets": ["f"]})
    monkeypatch.setattr(continuations, "worker_can_fix", lambda coverage, claim: fixable)
    monkeypatch.setattr(continuations, "coverage_defect",
        lambda coverage, claims, sources: {"code": "strict_coverage_required"})
    monkeypatch.setattr(continuations, "grounding_defect",
        lambda session, claims, sources: {"code": "strict_grounding_failed"})
    allowed = {"continuation_limits": {"repair_cycles": 1}, "allowed_effects": ["revise"],
        "host_capability_refs": {"revise": "grant"}}
    session = SimpleNamespace(policy=SimpleNamespace(to_dict=lambda: allowed),
        execution=SimpleNamespace(profile=SimpleNamespace(role_scopes=None)))
    row = {"claim": {"id": "c", "question_slug": "q", "qualification": qualification}, "reasons": reasons}

    defects = native._repair_defects(session, {"usage": {"repair_cycles": 0}}, [row], [{"source_id": "web:a"}])

    assert [defect["code"] for defect in defects] == codes
    assert native._repair_defects(session, {"usage": {"repair_cycles": 1}}, [row], []) == []
