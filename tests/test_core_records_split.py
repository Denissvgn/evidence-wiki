"""The normalized-record checks that need no workspace live in a core stem, and every old name still reaches them.

``_core_records`` holds the record splitter, the frontmatter, format-version, section, parse-warning,
rendered-coverage and structured-view block checks of ``_normalized_contract``, the usage-claim
predicates of ``_usage_gate`` with ``CLAIM_KEYS``, the three evidence-profile functions and the
predicates that decide whether a record is held to a profile check. Each old stem keeps its names,
bound to the core objects. ``validate_normalized_record`` composes the core half: it must report
what ``validate_document`` reports with no project root, apart from the checks that read files.
"""

from __future__ import annotations

import copy
import itertools
import time
from pathlib import Path

import pytest
import yaml

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
#: old stem -> old name -> core name.
BINDINGS = {
    "_normalized_contract": {name: name for name in (
        "NORMALIZED_FORMAT_VERSION", "ACCEPTED_NORMALIZED_FORMATS", "LEGACY_NORMALIZED_FORMAT_VERSION",
        "NATIVE_NORMALIZER_NAMES", "RECORD_TYPE", "ALLOWED_STATUSES", "REQUIRED_SECTIONS", "PARSE_WARNINGS_SECTION",
        "FRONTMATTER_MISSING", "FRONTMATTER_INVALID", "FORMAT_VERSION_UNSUPPORTED", "SECTIONS_INVALID",
        "MANIFEST_MISMATCH", "WARNINGS_INCONSISTENT", "RENDERED_COVERAGE_INVALID", "STRUCTURED_VIEW_INVALID",
        "QUALIFIED_PACKET_INVALID", "EXECUTION_EVIDENCE_INVALID", "MARKET_EVIDENCE_INVALID", "USAGE_EVIDENCE_INVALID",
        "HOST_CAPTURE_INVALID", "VIOLATION_CODES", "ADAPTER_EXTRACTION_METHOD", "RENDERED_COVERAGE_KEYS",
        "RENDERED_COVERAGE_SECTION_KEYS", "RENDERED_COVERAGE_RATIO_TOLERANCE", "STRUCTURED_VIEW_KEYS",
        "STRUCTURED_VIEW_MAX_DEPTH", "CONTENT_HASH_RE", "CONTRACT_DOCUMENT", "DEFAULT_REMEDIATION", "Violation",
        "split_record", "effective_format_version", "normalizer_name", "is_native_record", "check_frontmatter",
        "check_format_version", "section_order", "check_sections", "section_body", "check_parse_warnings",
        "validate_rendered_coverage_block", "check_rendered_coverage", "validate_structured_payload",
        "validate_structured_view_block", "_string_list", "_structured_violation")},
    "_usage_gate": {name: name for name in ("documents_with_metadata", "claims", "requires_authority")},
    "_evidence_usage": {"CLAIM_KEYS": "CLAIM_KEYS"},
    "_execution_evidence": {"PROFILE": "EXECUTION_PROFILE", "profile_for": "execution_profile_for"},
    "_market_evidence": {"PROFILE": "MARKET_PROFILE", "profile_for": "market_profile_for"},
    "_qualified_packet": {"PROFILE": "PACKET_PROFILE", "profile_for": "packet_profile_for",
                          "IntakeInvalid": "IntakeInvalid"},
}
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_records_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
@pytest.mark.parametrize("stem", sorted(BINDINGS))
def test_every_moved_name_is_the_core_object(tree, stem):
    module = fresh(tree, stem)
    core = module._core_records
    for old, new in BINDINGS[stem].items():
        assert getattr(module, old) is getattr(core, new), old
    callables = [getattr(core, new) for new in BINDINGS[stem].values() if callable(getattr(core, new))]
    assert all(value.__module__ == "_core_records" for value in callables)


@each_tree
def test_one_intake_refusal_class_is_shared(tree):
    packet = fresh(tree, "_qualified_packet")
    artifacts = packet._record_artifacts if hasattr(packet, "_record_artifacts") else None
    assert packet.IntakeInvalid is packet._core_records.IntakeInvalid
    with pytest.raises(packet.IntakeInvalid, match="unsupported_or_conflicting_intake_profile"):
        packet.profile_for({}, {"metadata": {"codebase_intake_profile": "other/v1"}})
    if artifacts is not None:
        assert artifacts.IntakeInvalid is packet.IntakeInvalid


@each_tree
def test_the_core_stem_imports_no_engine_stem(tree):
    source = (REPO_ROOT / tree / "_core_records.py").read_text(encoding="utf-8")
    imported = {line.split()[1] for line in source.splitlines() if line.startswith(("import ", "from "))}
    assert imported <= {"__future__", "json", "re", "collections.abc", "dataclasses", "datetime", "typing",
                        "_core_bounds", "_html_usability_profile", "_yaml_safe"}


# --------------------------------------------------------------------------- engine checks use the core predicates

@each_tree
@pytest.mark.parametrize(("check", "predicate", "frontmatter"), [
    ("check_host_capture", "declares_host_capture", {"source_id": "s", "extraction_method": "host_text"}),
    ("check_qualified_packet", "declares_qualified_packet", {"source_id": "s", "qualified_context": {"profile": "x"}}),
    ("check_execution_evidence", "declares_execution_evidence", {"source_id": "s", "execution_evidence": {"profile": "x"}}),
    ("check_market_evidence", "declares_market_evidence", {"source_id": "s", "market_evidence": {"profile": "x"}}),
])
def test_engine_profile_checks_are_gated_by_the_core_predicate(tree, check, predicate, frontmatter, monkeypatch):
    contract = fresh(tree, "_normalized_contract")
    arguments = ((None, {}, frontmatter, "") if check == "check_host_capture" else (None, {}, {}, frontmatter))
    assert getattr(contract, check)(*arguments), "the declared record is checked"
    monkeypatch.setattr(contract._core_records, predicate, lambda *args: False)
    assert getattr(contract, check)(*arguments) == []


# --------------------------------------------------------------------------- the core entry point

BASE = (REPO_ROOT / "examples/urban-heat-resilience-workspace/sources/normalized"
        / "raw--raw-data-heat-plan-comparison-a106c345d8.md").read_text(encoding="utf-8")
SOURCE_ID = "raw:raw-data-heat-plan-comparison-a106c345d8"


def record_text(changes: dict | None = None, removed: tuple[str, ...] = (), body: str | None = None) -> str:
    _, block, rest = BASE.split("---\n", 2)
    frontmatter = yaml.safe_load(block)
    frontmatter.update(copy.deepcopy(changes or {}))
    for key in removed:
        frontmatter.pop(key, None)
    return "---\n" + yaml.safe_dump(frontmatter, sort_keys=False) + "---\n" + (rest if body is None else body)


V2_CAPTURE = {"host_capture": {"schema_version": "evidence-host-capture/v2"}}
STRUCTURED = {"path": "raw--raw-data-heat-plan-comparison-a106c345d8.structured.json",
              "content_hash": "sha256:" + "0" * 64}
#: The record's source id has no manifest entry.
MISSING = object()
#: (label, record text, manifest entry for the record (None: an empty one; MISSING: none), config)
CASES = [
    ("valid", record_text(), None, {}),
    ("no-frontmatter", "# Title\n\nNo frontmatter.\n", None, {}),
    ("unterminated", "---\ntype: normalized_source\n", None, {}),
    ("invalid-yaml", "---\ntype: [unclosed\n---\nbody\n", None, {}),
    ("not-a-mapping", "---\n- a\n- b\n---\nbody\n", None, {}),
    ("empty-frontmatter", "---\n---\nbody\n", None, {}),
    ("repeated-key", record_text().replace("\nstatus:", "\nstatus: failed\nstatus:", 1), None, {}),
    ("wrong-type", record_text({"type": "other"}), None, {}),
    ("format-unsupported", record_text({"normalized_format": 9}), None, {}),
    ("format-not-int", record_text({"normalized_format": "1"}), None, {}),
    ("missing-sections", record_text(body="# Only a title\n"), None, {}),
    ("parse-warnings-inconsistent", record_text({"parse_warnings": ["late"]}), None, {}),
    ("rendered-coverage-bad", record_text({"extraction_method": "adapter", "rendered_coverage": {"ratio": 2}}), None, {}),
    ("structured-block-valid", record_text({"structured_view": STRUCTURED}), None, {}),
    ("structured-block-bad", record_text({"structured_view": {"path": 3}}), None, {}),
    ("structured-block-not-mapping", record_text({"structured_view": "x"}), None, {}),
    ("packet-frontmatter", record_text({"qualified_context": {"profile": "qualified_context_packet/v1"}}), None, {}),
    ("packet-frontmatter-bad", record_text({"qualified_context": {"profile": "other/v1"}}), None, {}),
    ("packet-frontmatter-not-mapping", record_text({"qualified_context": "yes"}), None, {}),
    ("packet-metadata", record_text(), {"metadata": {"codebase_intake_profile": "qualified_context_packet/v1"}}, {}),
    ("packet-config", record_text(), {"kind": "codebase_architecture"},
     {"integrations": {"codebase_analysis": {"intake_profile": "qualified_context_packet/v1"}}}),
    ("packet-config-conflict", record_text({"qualified_context": {"profile": "qualified_context_packet/v1"}}),
     {"kind": "codebase_architecture"}, {"integrations": {"codebase_analysis": {"intake_profile": "other/v1"}}}),
    ("packet-config-without-kind", record_text(), {},
     {"integrations": {"codebase_analysis": {"intake_profile": "qualified_context_packet/v1"}}}),
    ("execution-kind", record_text(), {"kind": "execution_evidence"}, {}),
    ("execution-frontmatter-bad", record_text({"execution_evidence": {"profile": "other"}}), None, {}),
    ("execution-metadata-not-mapping", record_text({"execution_evidence": {"profile": "execution_evidence/v1"}}),
     {"metadata": ["not", "a", "mapping"]}, {}),
    ("execution-metadata", record_text(), {"metadata": {"execution_profile": "execution_evidence/v1"}}, {}),
    ("market-kind", record_text(), {"kind": "market_evidence"}, {}),
    ("market-frontmatter-bad", record_text({"market_evidence": {"profile": "other"}}), None, {}),
    ("market-metadata", record_text(), {"metadata": {"market_profile": "market_evidence/v1"}}, {}),
    ("usage-denied", record_text({"retrieval_eligible": False}), None, {}),
    ("usage-not-boolean", record_text({"retrieval_eligible": "yes"}), None, {}),
    ("usage-allowed", record_text({"retrieval_eligible": True}), None, {}),
    ("usage-revision-bad", record_text({"usage_revision_id": "nope"}), None, {}),
    ("usage-revision-good", record_text({"usage_revision_id": "sha256:" + "a" * 64}), None, {}),
    ("usage-revisions-conflict", record_text({"usage_revision_id": "sha256:" + "a" * 64}),
     {"metadata": {"usage_revision_id": "sha256:" + "b" * 64}}, {}),
    ("usage-policy", record_text({"usage_policy": {"signed": True}}), None, {}),
    ("usage-configured", record_text(), None, {"evidence_usage": {"state_id": "s"}}),
    ("usage-market-provenance", record_text(), {"provenance": {"market_profile": "x"}}, {}),
    ("host-capture-kind", record_text(), {"kind": "host_capture"}, {}),
    ("host-capture-text", record_text({"extraction_method": "host_text"}), None, {}),
    ("host-capture-frontmatter", record_text({"host_capture": {"profile": 1}}), None, {}),
    ("host-capture-placeholder", record_text({"status": "failed", "evidence_usable": False,
                                              "unusable_evidence_reasons": ["host_capture_invalid"]}),
     {"kind": "host_capture"}, {}),
    ("host-capture-placeholder-usable", record_text({"status": "failed", "evidence_usable": True,
                                                     "unusable_evidence_reasons": ["host_capture_invalid"]}),
     {"kind": "host_capture"}, {}),
    ("host-capture-v2", record_text({"extraction_method": "host_text"}),
     {"kind": "host_capture", "provenance": V2_CAPTURE}, {}),
    ("host-capture-v2-placeholder", record_text({"status": "failed", "evidence_usable": False,
                                                 "unusable_evidence_reasons": ["host_capture_invalid"]}),
     {"kind": "host_capture", "provenance": V2_CAPTURE}, {}),
    ("everything", record_text({"qualified_context": {"profile": "x"}, "execution_evidence": {"profile": "x"},
                                "market_evidence": None, "retrieval_eligible": False, "normalized_format": 7,
                                "extraction_method": "host_text"}),
     {"kind": "market_evidence"}, {"evidence_usage": {}}),
    ("manifest-entry-missing", record_text(), MISSING, {}),
    ("manifest-entry-missing-manual", record_text({"source_id": "manual:heat-notes"}), MISSING, {}),
    ("manifest-entry-missing-blank-id", record_text({"source_id": "  "}), MISSING, {}),
    ("manifest-raw-path-omitted", record_text(), {"raw_paths": ["raw/data/elsewhere.csv"]}, {}),
    ("manifest-fingerprint-differs", record_text({"raw_fingerprint": "sha256:" + "1" * 64}),
     {"raw_fingerprint": "sha256:" + "2" * 64}, {}),
    ("manifest-fingerprint-agrees", record_text({"raw_fingerprint": "sha256:" + "1" * 64}),
     {"raw_fingerprint": "sha256:" + "1" * 64}, {}),
    ("manifest-missing-with-profile", record_text({"execution_evidence": {"profile": "execution_evidence/v1"}}),
     MISSING, {}),
    ("padded-id-host-capture-kind", record_text({"source_id": f" {SOURCE_ID} "}), {"kind": "host_capture"}, {}),
    ("padded-id-execution-kind", record_text({"source_id": f"{SOURCE_ID}\n"}), {"kind": "execution_evidence"}, {}),
    ("padded-id-market-metadata", record_text({"source_id": f"\t{SOURCE_ID}"}),
     {"metadata": {"market_profile": "market_evidence/v1"}}, {}),
    ("padded-id-packet-config", record_text({"source_id": f" {SOURCE_ID}"}), {"kind": "codebase_architecture"},
     {"integrations": {"codebase_analysis": {"intake_profile": "qualified_context_packet/v1"}}}),
]


def manifest_for(entry) -> dict:
    if entry is MISSING:
        return {}
    return {SOURCE_ID: dict(entry or {}, id=SOURCE_ID)}


def workspace_result(contract, root: Path, text: str, manifest: dict, config: dict) -> list:
    """What the engine reports with no project root for the record stored where its source id resolves to.

    The structured-view check is narrowed to the block by the caller: the sidecar it binds is a file.
    """
    frontmatter, _body, _error = contract.split_record(text)
    source_id = frontmatter.get("source_id") if isinstance(frontmatter, dict) else None
    if isinstance(source_id, str) and source_id.strip():
        path = contract.expected_record_path(root, source_id.strip())
    else:
        path = root / "record.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return contract.validate_record(path, manifest_by_id=manifest, normalized_root=root, project_root=None,
                                    config=config)


@pytest.fixture
def no_host_state(monkeypatch):
    monkeypatch.delenv("EVIDENCE_WIKI_STATE_DIR", raising=False)


@each_tree
@pytest.mark.parametrize(("label", "text", "entry", "config"), CASES, ids=[case[0] for case in CASES])
def test_the_core_entry_point_reports_what_the_engine_reports_without_a_root(
        tree, label, text, entry, config, tmp_path, monkeypatch, no_host_state):
    contract = fresh(tree, "_normalized_contract")
    core = contract._core_records
    monkeypatch.setattr(contract, "check_structured_view", lambda path, frontmatter, root: (
        core.validate_structured_view_block(frontmatter["structured_view"])
        if frontmatter.get("structured_view") is not None else []))
    manifest = manifest_for(entry)
    usage = fresh(tree, "_evidence_usage")
    expected = workspace_result(contract, tmp_path, text, manifest, config)
    actual = core.validate_normalized_record(text, manifest_by_id=manifest, config=config,
                                             usage_configured=usage.configured(config))
    assert [violation.to_dict() for violation in actual] == [violation.to_dict() for violation in expected]


@pytest.mark.parametrize(("label", "fields"), [
    ("manifest-entry-missing", ["source_id"]), ("manifest-entry-missing-manual", []),
    ("manifest-entry-missing-blank-id", []), ("manifest-raw-path-omitted", ["raw_paths"]),
    ("manifest-fingerprint-differs", ["raw_fingerprint"]), ("manifest-fingerprint-agrees", []),
])
def test_the_manifest_entry_is_checked_without_the_record_file(label, fields):
    core = fresh(TREES[0], "_core_records")
    [(_label, text, entry, config)] = [case for case in CASES if case[0] == label]
    violations = core.validate_normalized_record(text, manifest_by_id=manifest_for(entry), config=config,
                                                 usage_configured=False)
    assert [violation.field for violation in violations if violation.code == core.MANIFEST_MISMATCH] == fields


def test_the_cases_reach_every_kind_of_violation(tmp_path):
    core = fresh(TREES[0], "_core_records")
    seen = set()
    for _label, text, entry, config in CASES:
        manifest = manifest_for(entry)
        for violation in core.validate_normalized_record(text, manifest_by_id=manifest, config=config,
                                                         usage_configured="evidence_usage" in config):
            seen.add((violation.code, violation.message if violation.field in {
                "host_capture", "qualified_context", "execution_evidence", "market_evidence",
                "usage_revision_id"} else None))
    codes = {code for code, _ in seen}
    assert set(core.VIOLATION_CODES) <= codes
    reasons = {message for _, message in seen if message}
    assert {"packet_original_context_required", "unsupported_or_conflicting_intake_profile",
            "execution_original_context_required", "unsupported_or_conflicting_execution_profile",
            "invalid_source_metadata", "market_original_context_required", "unsupported_market_profile",
            "usage_original_context_required", "usage_permission_denied", "usage_requires_explicit_booleans",
            "invalid_usage_revision_claim", "conflicting_usage_revision_claims",
            "workspace_usage_policy_not_authoritative", "host_capture_original_or_qualifications_invalid",
            "capture_normalization_original_or_stored_consistency_invalid"} <= reasons


@each_tree
def test_a_frontmatter_key_that_a_mapping_holds_twice_is_reported(tree):
    core = fresh(tree, "_core_records")

    def fields(added: str) -> list[str]:
        text = record_text().replace("\n---\n", f"\n{added}---\n", 1)
        found = core.validate_normalized_record(text, manifest_by_id=manifest_for(None), usage_configured=False)
        assert {violation.code for violation in found} <= {core.FRONTMATTER_INVALID}
        assert all(violation.field in violation.message for violation in found)
        return [violation.field for violation in found]

    assert fields("extra: 1\n") == []
    assert fields(f"source_id: {SOURCE_ID}\n") == ["source_id"]
    assert fields("extra: {a: 1, b: {c: 1, c: 2}, a: 2}\n") == ["extra.b.c", "extra.a"][::-1]
    assert fields("extra: [{a: 1, a: 1, a: 1}, {a: 1}]\n") == ["extra.a"]
    assert fields("base: &b {a: 1}\nextra: [*b, *b, {<<: *b, a: 2}]\nmore: {<<: *b, <<: *b}\n") == []
    assert fields("extra: {1: a, '1': b}\n") == []


@pytest.mark.parametrize(("depth", "repeats"), [(600, 3_000), (300, 20_000)])
def test_repeated_keys_below_many_others_take_no_time(depth, repeats):
    core = fresh(TREES[0], "_core_records")
    many = ", ".join("k: 1" for _ in range(repeats))
    text = record_text().replace("\n---\n", f"\nx: {'{\"\": ' * depth}{{{many}}}{'}' * depth}\n---\n", 1)
    started = time.process_time()
    [found] = core.validate_normalized_record(text, manifest_by_id=manifest_for(None), usage_configured=False)
    assert found.field == "…" + "." * 119 + "k" and time.process_time() - started < 5


def test_repeated_keys_below_long_names_take_little_room():
    core = fresh(TREES[0], "_core_records")
    many = ", ".join(f"k{number}: 1, k{number}: 2" for number in range(3_000))
    text = record_text().replace("\n---\n", f"\n? {'a' * 100_000}\n: {{{many}}}\n---\n", 1)
    found = core.validate_normalized_record(text, manifest_by_id=manifest_for(None), usage_configured=False)
    assert len(found) == 20 and found[0].field.startswith("…aaa") and found[0].field.endswith("a.k0")
    assert sum(len(str(violation.to_dict())) for violation in found) < 20_000


@each_tree
def test_usage_configuration_is_an_explicit_input(tree, monkeypatch):
    core = fresh(tree, "_core_records")
    monkeypatch.setenv("EVIDENCE_WIKI_STATE_DIR", "/nonexistent-state")
    text = record_text()
    manifest = manifest_for(None)
    assert core.validate_normalized_record(text, manifest_by_id=manifest, usage_configured=False) == []
    [violation] = core.validate_normalized_record(text, manifest_by_id=manifest, usage_configured=True)
    assert (violation.code, violation.message) == (core.USAGE_EVIDENCE_INVALID, "usage_original_context_required")
    for value in (None, 0, 1, "yes"):
        with pytest.raises(TypeError):
            core.validate_normalized_record(text, usage_configured=value)
    with pytest.raises(TypeError, match="usage_configured"):
        core.validate_normalized_record(text)


@each_tree
def test_the_host_capture_placeholder_passes_only_as_the_normalizer_writes_it(tree):
    core = fresh(tree, "_core_records")
    placeholder = {"status": "failed", "evidence_usable": False, "unusable_evidence_reasons": ["host_capture_invalid"]}
    assert core.unattested_host_capture_issues({"kind": "host_capture"}, placeholder) == []
    for key, value in (("status", "partial"), ("evidence_usable", None), ("host_capture", {"profile": 1}),
                       ("unusable_evidence_reasons", ["other"])):
        assert core.unattested_host_capture_issues({"kind": "host_capture"}, dict(placeholder, **{key: value})) == [
            "host_capture_original_or_qualifications_invalid"], key
    v2 = {"kind": "host_capture", "provenance": V2_CAPTURE}
    assert core.unattested_host_capture_issues(v2, placeholder) == [
        "capture_normalization_original_or_stored_consistency_invalid"]


# --------------------------------------------------------------------------- a padded source id

#: (label, manifest entry fields, config): an entry that holds the record to a profile check.
PROFILE_ENTRIES = [
    ("host-capture-kind", {"kind": "host_capture"}, {}),
    ("execution-kind", {"kind": "execution_evidence"}, {}),
    ("execution-metadata", {"metadata": {"execution_profile": "execution_evidence/v1"}}, {}),
    ("market-kind", {"kind": "market_evidence"}, {}),
    ("market-metadata", {"metadata": {"market_profile": "market_evidence/v1"}}, {}),
    ("packet-config", {"kind": "codebase_architecture"},
     {"integrations": {"codebase_analysis": {"intake_profile": "qualified_context_packet/v1"}}}),
    ("packet-metadata", {"metadata": {"codebase_intake_profile": "qualified_context_packet/v1"}}, {}),
    ("usage-metadata", {"metadata": {"retrieval_eligible": False}}, {}),
]
PADDINGS = [(" ", " "), ("\t", "\n"), (" ", ""), ("", "\r\n")]
PROFILE_CODES = {"NORMALIZED_CONTRACT_HOST_CAPTURE_INVALID", "NORMALIZED_CONTRACT_QUALIFIED_PACKET_INVALID",
                 "NORMALIZED_CONTRACT_EXECUTION_EVIDENCE_INVALID", "NORMALIZED_CONTRACT_MARKET_EVIDENCE_INVALID",
                 "NORMALIZED_CONTRACT_USAGE_EVIDENCE_INVALID"}


def profile_codes(violations) -> set[str]:
    return {item["code"] for item in violations} & PROFILE_CODES


def padded_id_refused(violations) -> bool:
    return any(item["code"] == "NORMALIZED_CONTRACT_FRONTMATTER_INVALID" and item["field"] == "source_id"
               for item in violations)


def workspace_violations(contract, root: Path, text: str, manifest: dict, config: dict, *, with_root: bool) -> list:
    path = contract.expected_record_path(root / "sources" / "normalized", SOURCE_ID)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    violations = contract.validate_record(path, manifest_by_id=manifest, normalized_root=path.parent,
                                          project_root=root if with_root else None, config=config)
    return [violation.to_dict() for violation in violations]


@each_tree
@pytest.mark.parametrize("with_root", [False, True], ids=["no-root", "root"])
@pytest.mark.parametrize(("label", "entry", "config"), PROFILE_ENTRIES, ids=[case[0] for case in PROFILE_ENTRIES])
def test_a_padded_source_id_is_held_to_its_entrys_profile_checks_in_the_workspace(
        tree, with_root, label, entry, config, tmp_path, no_host_state):
    contract = fresh(tree, "_normalized_contract")
    manifest = manifest_for(entry)
    plain = workspace_violations(contract, tmp_path / "plain", record_text(), manifest, config, with_root=with_root)
    # The entry must hold the plain record to a profile check, or a padded one passing it would prove nothing.
    assert profile_codes(plain), plain
    assert not padded_id_refused(plain)
    for before, after in PADDINGS:
        text = record_text({"source_id": before + SOURCE_ID + after})
        padded = workspace_violations(contract, tmp_path / repr(before + after), text, manifest, config,
                                      with_root=with_root)
        assert padded_id_refused(padded), (before, after, padded)
        assert profile_codes(padded) == profile_codes(plain), (before, after, padded)


@pytest.mark.parametrize(("label", "entry", "config"), PROFILE_ENTRIES, ids=[case[0] for case in PROFILE_ENTRIES])
def test_a_padded_source_id_is_held_to_its_entrys_profile_checks_by_the_library(label, entry, config, no_host_state):
    from evidence_wiki import verification

    manifest = manifest_for(entry)
    plain = verification.validate_normalized_record(record_text(), manifest_by_id=manifest, config=config,
                                                    usage_configured=False)
    assert profile_codes(plain), plain
    assert not padded_id_refused(plain)
    for before, after in PADDINGS:
        padded = verification.validate_normalized_record(record_text({"source_id": before + SOURCE_ID + after}),
                                                         manifest_by_id=manifest, config=config, usage_configured=False)
        assert padded_id_refused(padded), (before, after, padded)
        assert profile_codes(padded) == profile_codes(plain), (before, after, padded)


@each_tree
def test_only_surrounding_whitespace_in_a_source_id_is_refused(tree):
    core = fresh(tree, "_core_records")
    for value in ("data:a", "data:a b", "data:a​", "manual:notes"):
        assert not [item for item in core.check_frontmatter({"source_id": value}) if item.field == "source_id"], value
    for value in (" data:a", "data:a ", "\ndata:a", "data:a　"):
        [violation] = [item for item in core.check_frontmatter({"source_id": value}) if item.field == "source_id"]
        assert (violation.code, violation.actual) == (core.FRONTMATTER_INVALID, repr(value))
    # Other required text fields keep accepting surrounding whitespace.
    assert not [item for item in core.check_frontmatter({"source_id": "a", "source_kind": " pdf ", "manifest_path": " m "})
                if item.field in {"source_kind", "manifest_path"}]
