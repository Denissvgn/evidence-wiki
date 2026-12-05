"""``evidence_wiki.verification``: workspace-free verification over the packaged scripts."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

import evidence_wiki  # noqa: E402
from evidence_wiki import errors, verification  # noqa: E402
from evidence_wiki._script_host import load_packaged_script, shared_assets_root  # noqa: E402
from evidence_wiki.host_context import HostContext  # noqa: E402

POLICY = {"mode": "exact", "precision": 28, "scale": None, "rounding": "ROUND_HALF_EVEN"}
SECTIONS = ("Citation Metadata", "Abstract", "Outline", "Extracted Text", "Figures and Tables", "Links",
            "Raw Source Paths", "Parse Warnings")
BODY = "\n# Title\n\n" + "".join(f"## {name}\n\nx\n\n" for name in SECTIONS)


def script(stem):
    return load_packaged_script(shared_assets_root(), stem)


def frontmatter(**extra):
    base = {"type": "normalized_source", "normalized_format": 1, "source_id": "a", "source_kind": "structured_data",
            "status": "content_extracted", "evidence_usable": True, "created": "2026-08-07", "updated": "2026-08-07",
            "raw_paths": ["raw/data/a.json"], "manifest_path": "sources/manifest.jsonl",
            "normalizer": {"name": "autoseller-normalize", "version": "1.4.0"}, "parse_warnings": []}
    return {**base, **extra}


def test_the_module_is_reachable_from_the_package_and_exports_what_it_lists():
    assert evidence_wiki.verification is verification
    assert "verification" in evidence_wiki.__all__
    for name in verification.__all__:
        assert getattr(verification, name) is not None
        assert name in dir(verification)


def test_the_contract_declares_every_public_function():
    surface = set(evidence_wiki.contract()["library_api"]["surface"])
    declared = {f"verification.{name}" for name in verification.__all__ if name != "ComputationInvalid"
                and name != "Value"}
    assert declared <= surface
    rows = {row["operation"] for row in evidence_wiki.contract()["library_api"]["operations"]}
    assert declared <= rows


def test_unknown_attributes_are_refused():
    with pytest.raises(AttributeError):
        verification.not_a_function  # noqa: B018


def test_quote_match_reports_the_kind_of_match_and_the_count():
    assert verification.quote_match("a b a", "a") == {"match_type": "exact", "occurrence_count": 2}
    assert verification.quote_match("Price  of Gold", "price of gold") == {"match_type": "normalized",
                                                                         "occurrence_count": 1}
    assert verification.quote_match("exten-\nded", "extended")["match_type"] == "normalized_dehyphenated"
    assert verification.quote_match("abc", "xyz") == {"match_type": None, "occurrence_count": 0}


def test_resolve_text_anchor_selects_title_page_and_section():
    text = "# Intro\nwords\n## Part\ninside\n# Next\nafter"
    selected, found = verification.resolve_text_anchor({"title": "T"}, text, "Part")
    assert found == {"type": "section", "label": "Part", "status": "matched"} and "inside" in selected
    assert verification.resolve_text_anchor({"title": "T"}, text, "title") == (
        "T", {"type": "title", "label": "normalized title", "status": "matched"})
    assert verification.resolve_text_anchor({}, text, None) == (text, {"type": None, "label": None,
                                                                    "status": "not_requested"})
    assert verification.resolve_text_anchor({}, text, "Missing")[1]["status"] == "not_found"


def test_pointers_resolve_and_scalars_compare_by_equality():
    document = {"items": [{"price": "23.99"}], "flag": True}
    reached = verification.resolve_pointer(document, "/items/0/price")
    assert reached.ok and reached.value == "23.99" and reached.pointer == "/items/0/price"
    assert verification.resolve_pointer(document, "/items/3").ok is False
    assert verification.anchor_expected_matches("It\u2019s", "it's")
    assert verification.anchor_expected_matches(23.99, "23.990")
    assert not verification.anchor_expected_matches(23.99, "23.99 EUR")
    assert not verification.anchor_expected_matches({"price": 1}, "1")


def test_split_record_returns_frontmatter_body_and_the_reason_for_a_refusal():
    assert verification.split_record("---\na: 1\n---\nbody") == ({"a": 1}, "body", None)
    assert verification.split_record("no frontmatter") == (None, "no frontmatter", "missing YAML frontmatter")
    assert verification.split_record("---\na: 1\n")[2] == "unterminated YAML frontmatter"
    assert verification.split_record("---\n- a\n---\n")[2] == "frontmatter must be a mapping"


def validated(frontmatter_value, body=BODY, **extra):
    return verification.validate_document(Path("sources/normalized/a.md"), frontmatter_value, body,
                                          manifest_by_id={"a": {"raw_paths": ["raw/data/a.json"]}},
                                          normalized_root=Path("sources/normalized"), **extra)


def test_a_clean_record_has_no_violations_and_a_broken_one_names_the_field():
    assert validated(frontmatter()) == []
    broken = validated(frontmatter(status="nonsense"))
    assert [item.field for item in broken] == ["status"]
    assert broken[0].to_dict()["code"] == "NORMALIZED_CONTRACT_FRONTMATTER_INVALID"


@pytest.mark.parametrize("block,reason", [
    ({"qualified_context": {"profile": "qualified_context_packet/v1"}}, "packet_original_context_required"),
    ({"execution_evidence": {"profile": "execution_evidence/v1"}}, "execution_original_context_required"),
    ({"market_evidence": {"profile": "market_evidence/v1"}}, "market_original_context_required"),
    ({"host_capture": {}}, "host_capture_original_or_qualifications_invalid"),
])
def test_evidence_only_a_workspace_can_authenticate_is_never_reported_clean(block, reason):
    assert reason in [item.message for item in validated(frontmatter(**block))]


def test_a_configured_usage_claim_is_never_reported_clean():
    reasons = [item.message for item in validated(frontmatter(), config={"evidence_usage": {}})]
    assert reasons == ["usage_original_context_required"]


def test_validate_document_equals_the_script_called_without_a_project_root():
    owner = script("_normalized_contract")
    cases = [frontmatter(), frontmatter(status="x"), frontmatter(source_id=None),
             frontmatter(execution_evidence={"profile": "execution_evidence/v1"}),
             frontmatter(usage_revision_id="r"), frontmatter(host_capture={})]
    for record in cases:
        for config in (None, {"evidence_usage": {}}):
            expected = owner.validate_document(Path("a.md"), record, BODY, manifest_by_id={}, normalized_root=Path("n"),
                                               project_root=None, config=config)
            observed = verification.validate_document(Path("a.md"), record, BODY, manifest_by_id={},
                                                      normalized_root=Path("n"), config=config)
            assert [item.to_dict() for item in observed] == [item.to_dict() for item in expected]


def test_validate_document_has_no_workspace_root_parameter():
    with pytest.raises(TypeError):
        validated(frontmatter(), project_root=Path("."))


def test_expression_references_and_the_evaluator():
    assert verification.expression_references("record.amount + min(a, 1)") == {"record.amount", "a"}
    evaluator = verification.Evaluator(POLICY)
    price = verification.Value(Decimal("1.5"), frozenset({"price"}))
    result = evaluator.evaluate("price * 2", {"price": price})
    assert (result.value, result.lineage, result.rounded) == (Decimal("3.0"), frozenset({"price"}), False)
    assert evaluator.render(result)["value"] == "3"
    assert evaluator.render(evaluator.evaluate("0.1 + 0.2", {}))["value"] == "0.3"


def test_the_evaluator_classes_are_the_packaged_ones_every_time():
    expressions = script("_computation_expression")
    for name in ("Evaluator", "Value", "ComputationInvalid"):
        assert getattr(verification, name) is getattr(expressions, name)


def test_refusals_keep_their_class_and_reason_string():
    with pytest.raises(verification.ComputationInvalid) as raised:
        verification.expression_references("")
    assert isinstance(raised.value, ValueError) and str(raised.value) == "computation_expression_bound"
    with pytest.raises(verification.ComputationInvalid, match="computation_arithmetic_invalid"):
        verification.Evaluator({})
    with pytest.raises(verification.ComputationInvalid, match="computation_variable_missing"):
        verification.Evaluator(POLICY).evaluate("x", {})
    assert not issubclass(verification.ComputationInvalid, errors.EvidenceWikiError)


def test_a_bad_argument_is_the_callers_error_and_is_not_translated():
    with pytest.raises((TypeError, AttributeError)):
        verification.quote_match(None, "a")


class Refusal(Exception):
    error_code = "TOOLING_MISSING"

    def to_envelope(self):
        return {"error_code": self.error_code, "message": "gone", "recoverable": False}


@pytest.mark.parametrize("raised,expected", [(Refusal(), errors.EvidenceWikiError), (SystemExit("Missing config: x"),
                                                                                    errors.EvidenceWikiError)])
def test_a_script_refusal_or_exit_becomes_a_typed_error(monkeypatch, raised, expected):
    def fail(*_args):
        raise raised

    monkeypatch.setattr(verification, "_packaged", lambda stem: SimpleNamespace(quote_match=fail))
    with pytest.raises(expected) as caught:
        verification.quote_match("a", "a")
    assert caught.value.error_code


CALLS = {
    "verification.quote_match": lambda: verification.quote_match("a", "a"),
    "verification.resolve_text_anchor": lambda: verification.resolve_text_anchor({}, "x", None),
    "verification.resolve_pointer": lambda: verification.resolve_pointer({}, ""),
    "verification.anchor_expected_matches": lambda: verification.anchor_expected_matches("a", "a"),
    "verification.split_record": lambda: verification.split_record("x"),
    "verification.validate_document": lambda: validated(frontmatter()),
    "verification.expression_references": lambda: verification.expression_references("a"),
}


@pytest.mark.parametrize("grant", sorted(CALLS))
def test_an_active_host_selection_needs_the_named_grant_and_no_path(tmp_path, grant):
    other = next(name for name in CALLS if name != grant)
    with HostContext([tmp_path], [other], "caller").activate(), pytest.raises(errors.EvidenceWikiError) as refused:
        CALLS[grant]()
    assert refused.value.details["reason"] == "host_operation_not_granted"
    with HostContext([tmp_path], [grant], "caller").activate():
        CALLS[grant]()


def test_the_module_needs_no_workspace_and_loads_no_wiki_engine():
    program = textwrap.dedent(f"""
        import sys
        sys.path.insert(0, {str(REPO_ROOT / "src")!r})
        from evidence_wiki import verification
        assert verification.quote_match("a", "a")["occurrence_count"] == 1
        loaded = sorted(name for name in sys.modules if name.split(".")[0] in {{"llm_wiki_engine", "llm_wiki"}})
        assert not loaded, loaded
    """)
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, cwd=REPO_ROOT.parent)
    assert done.returncode == 0, done.stderr
