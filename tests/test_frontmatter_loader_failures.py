"""A frontmatter value the YAML loader cannot build is an invalid record, never a traceback.

PyYAML raises more than ``yaml.YAMLError``: a ``ValueError`` for an impossible date (``created: 2026-13-45``), a decimal
integer past the interpreter's digit limit, a ``RecursionError`` for deep nesting, and a ``KeyError``, ``AttributeError``,
``IndexError`` or ``TypeError`` for an explicit tag the value does not fit. Each reader of frontmatter treats those as it
treats a ``YAMLError``. The tests here run on both script trees: the readers one by one, then ``lint.py`` and
``normalize_verify.py`` as scripts on a copy of the example workspace whose normalized record has a bad date.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

from tests import _conformance as conformance

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = REPO_ROOT / "examples" / "urban-heat-resilience-workspace"
RECORD = "sources/normalized/link--example-org-urban-heat-cooling-centers-dae8f9eb9f.md"
# Deep nesting is a RecursionError from the loader; the readers use different parsers, so that case is
# a loader replaced by one that raises it (``RECURSION``) and the page itself is a valid one.
RECURSION = "created: 2026-05-31"
# A loader failure of each other kind PyYAML shows for frontmatter text.
BAD_VALUES = {
    "impossible-date": "created: 2026-13-45",
    "over-long-integer": "created: " + "1" * (sys.get_int_max_str_digits() + 1) if sys.get_int_max_str_digits() else "created: 2026-02-30",
    "deep-nesting": RECURSION,
    "bool-tag-on-text": "created: !!bool abc",
    "timestamp-tag-on-text": "created: !!timestamp abc",
    "float-tag-on-empty-text": "created: !!float ''",
}
PAGE = "---\ntype: normalized_source\nsource_id: {id}\n{value}\n---\nbody\n"

def boom(*_args, **_kwargs):
    raise RecursionError("maximum recursion depth exceeded")


def load(target, stem, value, monkeypatch):
    """The script ``stem`` of ``target``, with its YAML loaders raising a RecursionError when ``value`` is ``RECURSION``."""
    module = target.fresh(stem)
    if value == RECURSION:
        for name in ("safe_load", "safe_load_current"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, boom)
        monkeypatch.setattr(yaml, "safe_load", boom)
        monkeypatch.setattr(yaml, "load", boom)
    return module


PAGE_TARGETS = pytest.mark.parametrize("target", conformance.TARGETS, ids=lambda target: target.name)
BAD = pytest.mark.parametrize("value", BAD_VALUES.values(), ids=BAD_VALUES.keys())


def page(value: str, source_id: str = "x") -> str:
    return PAGE.format(id=source_id, value=value)


def write(tmp_path: Path, value: str, source_id: str = "x") -> Path:
    path = tmp_path / "page.md"
    path.write_text(page(value, source_id), encoding="utf-8")
    return path


def reasons(raised) -> str:
    return " ".join(str(part) for part in (getattr(raised.value, "error_code", ""), *raised.value.args))


@PAGE_TARGETS
@BAD
def test_lint_reads_the_bad_frontmatter_as_invalid(target, value, tmp_path, monkeypatch):
    front, error = load(target, "lint", value, monkeypatch).load_frontmatter(write(tmp_path, value))
    assert front is None and error.startswith("invalid YAML frontmatter: ") and len(error) <= 600


@PAGE_TARGETS
@BAD
def test_workspace_status_reads_the_bad_frontmatter_as_empty(target, value, tmp_path, monkeypatch):
    assert load(target, "workspace_status", value, monkeypatch).load_frontmatter(write(tmp_path, value)) == {}


@PAGE_TARGETS
@BAD
def test_export_answers_reads_the_bad_page_as_having_no_frontmatter(target, value, monkeypatch):
    assert load(target, "export_answers", value, monkeypatch).split_page(page(value)) == (None, "body\n")


@PAGE_TARGETS
@BAD
def test_query_index_reads_the_bad_frontmatter_as_empty(target, value, monkeypatch):
    assert load(target, "query_index", value, monkeypatch).split_frontmatter(page(value)) == ({}, "body\n")


@PAGE_TARGETS
@BAD
def test_question_claim_refuses_the_bad_page_as_invalid(target, value, monkeypatch):
    module = load(target, "question_claim", value, monkeypatch)
    with pytest.raises(module.ClaimError) as raised:
        module.frontmatter_mapping(page(value).split("\n")[1:4])
    assert "PAGE_INVALID" in reasons(raised) and "invalid frontmatter YAML" in reasons(raised)


@PAGE_TARGETS
def test_question_claim_quotes_a_value_that_is_not_a_scalar_to_the_loader(target):
    render = target.fresh("question_claim").render_scalar
    assert render("2026-13-45", False) == '"2026-13-45"'
    assert render("plain words", False) == "plain words"


@PAGE_TARGETS
def test_question_resolve_does_not_reload_a_probe_the_loader_cannot_build(target):
    reloads = target.fresh("question_resolve")._reloads_bare
    assert reloads("2026-13-45", "2026-13-45") is False
    assert reloads("word", "word") is True


@PAGE_TARGETS
@BAD
def test_question_status_skips_the_bad_page(target, value, monkeypatch):
    assert load(target, "question_status", value, monkeypatch).frontmatter_from_text(page(value)) is None


@PAGE_TARGETS
@BAD
def test_evidence_policies_reads_the_bad_frontmatter_as_empty(target, value, tmp_path, monkeypatch):
    assert load(target, "_evidence_policies", value, monkeypatch).read_frontmatter(write(tmp_path, value)) == {}


@PAGE_TARGETS
@BAD
def test_normalize_sources_reads_the_bad_output_frontmatter_as_empty(target, value, tmp_path, monkeypatch):
    assert load(target, "normalize_sources", value, monkeypatch).read_output_frontmatter(write(tmp_path, value)) == {}


@PAGE_TARGETS
@BAD
def test_the_orchestration_controller_reports_the_bad_normalized_source(target, value, tmp_path, monkeypatch):
    module = load(target, "orchestration_controller", value, monkeypatch)
    path = write(tmp_path, value, source_id="raw:x")
    failure = module.normalized_source_quality_failure(tmp_path, path, {"id": "raw:x"})
    assert failure["reason"] == "normalized evidence has invalid YAML frontmatter" and len(failure["error"]) <= 600


@PAGE_TARGETS
@BAD
def test_the_orchestration_controller_rejects_a_blocked_question_baseline_with_a_bad_page(target, value, monkeypatch):
    module = load(target, "orchestration_controller", value, monkeypatch)
    blocked = "---\ntype: question\nstatus: blocked\nblocking_request_ids: [r1]\n" + value + "\n---\nbody\n"
    snapshot = {"status": "blocked", "blocking_request_ids": ["r1"], "page_blocking_request_ids": ["r1"],
                "source_ids_before": [], "page_before": blocked}
    assert module.valid_blocked_question_baseline({"q": snapshot}) is False
    if value == RECURSION:
        return
    # The same page without the bad value is a valid baseline, so the refusal above is the loader's.
    good = dict(snapshot, page_before=blocked.replace(value + "\n", "created: 2026-05-31\n"))
    assert module.valid_blocked_question_baseline({"q": good}) is True


@PAGE_TARGETS
@BAD
def test_the_usage_gate_refuses_bad_frontmatter_that_makes_claims(target, value, monkeypatch):
    module = load(target, "_usage_gate", value, monkeypatch)
    claim = page(value).replace("type: normalized_source", "type: normalized_source\nusage_policy: {}")
    with pytest.raises(module.UsageRefusal) as raised:
        module.bytes_have_claims("sources/normalized/x.md", claim.encode(), {})
    assert raised.value.details == {"reason": "usage_declarations_unreadable"}
    assert module.bytes_have_claims("sources/normalized/x.md", page(value).encode(), {}) is False


@PAGE_TARGETS
@BAD
def test_snapshot_verification_refuses_the_bad_normalized_metadata(target, value, monkeypatch):
    module = load(target, "_snapshot_verifier", value, monkeypatch)
    with pytest.raises(module.SnapshotInvalid, match="snapshot_normalized_metadata_invalid"):
        module.normalized_claims(page(value).encode(), "x", "revision")


@PAGE_TARGETS
@BAD
def test_snapshot_qualification_refuses_the_bad_normalized_metadata(target, value, monkeypatch):
    module = load(target, "_snapshot_qualifications", value, monkeypatch)
    source = {"descriptor": {"evidence_root": None, "normalized_path": "n.md"}}
    with pytest.raises(module.SnapshotInvalid, match="snapshot_normalized_metadata_invalid"):
        module.qualify_source(source, {"n.md": page(value).encode()})


@PAGE_TARGETS
@BAD
def test_temporal_replay_refuses_the_bad_normalized_metadata(target, value, monkeypatch):
    module = load(target, "_temporal_replay", value, monkeypatch)
    record = {"descriptor": {"normalized_path": "n.md"}, "files": {"n.md": page(value).encode()}, "source_id": "x"}
    with pytest.raises(module.EvidenceInvalid, match="temporal_normalized_metadata_invalid"):
        module.normalized_document(record, "revision", {})


@PAGE_TARGETS
def test_a_refusal_the_claim_loader_names_is_not_turned_into_an_invalid_value(target):
    """``ClaimLoader`` raises ``SnapshotInvalid`` itself (a ``ValueError``); its own reason must still be the one given."""
    module = target.fresh("_snapshot_verifier")
    with pytest.raises(module.SnapshotInvalid, match="snapshot_normalized_alias_unsupported"):
        module.normalized_claims(b"---\nsource_id: x\na: &a 1\nb: *a\n---\n", "x", "revision")


ALIAS_PAGE = b"---\nsource_id: x\na: &a 1\nb: *a\n---\n"


@PAGE_TARGETS
def test_snapshot_qualification_keeps_the_reason_the_claim_loader_names(target):
    module = target.fresh("_snapshot_qualifications")
    source = {"descriptor": {"evidence_root": None, "normalized_path": "n.md"}}
    with pytest.raises(module.SnapshotInvalid, match="snapshot_normalized_alias_unsupported"):
        module.qualify_source(source, {"n.md": ALIAS_PAGE})


@PAGE_TARGETS
def test_temporal_replay_keeps_the_reason_the_claim_loader_names(target):
    module = target.fresh("_temporal_replay")
    record = {"descriptor": {"normalized_path": "n.md"}, "files": {"n.md": ALIAS_PAGE}, "source_id": "x"}
    with pytest.raises(module.SnapshotInvalid, match="snapshot_normalized_alias_unsupported"):
        module.normalized_document(record, "revision", {})


@PAGE_TARGETS
@BAD
def test_materialization_refuses_the_bad_normalized_frontmatter(target, value, monkeypatch):
    """The usage view is replaced by one holding a single eligible revision whose record has the bad value."""
    module = load(target, "_usage_materialization", value, monkeypatch)
    revision = "sha256:" + "a" * 64
    record = {"source_id": "x", "descriptor": {"normalized_path": "n.md"}, "files": {"n.md": page(value).encode()}}
    view = types.SimpleNamespace(check=lambda *_args, **_kwargs: {"eligible": True, "reasons": []},
                                 state=types.SimpleNamespace(revisions={revision: record}))
    monkeypatch.setattr(module, "current_view", lambda *_args, **_kwargs: contextlib.nullcontext(view))
    with pytest.raises(module.EvidenceInvalid, match="normalized_revision_frontmatter_invalid"):
        module.materialize(None, {}, revision, None)


# --------------------------------------------------------------------------- the scripts, end to end

@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("scripts"))
    record = root / RECORD
    text = record.read_text(encoding="utf-8")
    record.write_text(text.replace("created: '2026-05-31'", "created: 2026-13-45"), encoding="utf-8")
    assert "created: 2026-13-45" in record.read_text(encoding="utf-8")
    return root


def run(target, script, root):
    return subprocess.run([sys.executable, str(target.directory / script), "--project-root", str(root), "--format", "json"],
                          capture_output=True, text=True, timeout=300, check=False)


@PAGE_TARGETS
def test_lint_finishes_on_a_workspace_with_a_bad_date_in_a_normalized_record(target, workspace):
    result = run(target, "lint.py", workspace)
    assert "Traceback" not in result.stderr and result.returncode == 0, result.stderr[-600:]
    assert json.loads(result.stdout)["source_coverage"]


@PAGE_TARGETS
def test_normalize_verify_reports_the_bad_date_as_an_invalid_record(target, workspace):
    result = run(target, "normalize_verify.py", workspace)
    assert "Traceback" not in result.stderr and result.returncode == 1, result.stderr[-600:]
    report = json.loads(result.stdout)
    assert "NORMALIZED_CONTRACT_FRONTMATTER_MISSING" in result.stdout and report["overall_result"] != "verified"
