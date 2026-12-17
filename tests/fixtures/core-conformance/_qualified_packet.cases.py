"""Conformance cases for ``_qualified_packet``: inputs and the intended outcome of each.

The profile test, ``profile_for``, is ``_core_records.packet_profile_for``; its vectors are in that stem's
file under that name, and the ledger below retires them here. The portable path rule, the strict
JSON reader, the validation of a delivery's manifest against its files and the constants
``VALIDATOR``, ``SUPERSEDED_VALIDATORS``, ``MANIFEST``, ``MAX_FILES`` and ``MAX_DEPTH`` are
``_core_packets``'s; their vectors moved there with that code, and the ledger below retires
them here.

The stem takes in a deposited qualified-context packet. Everything that decides from its
arguments alone is covered completely: the profile list, the delivery directory name and the
unavailable-validator refusal. The two functions that walk and capture a delivery directory
read the file system from their first statement and are excluded, and the opener of that
directory returns a context manager.

``inspect_packet`` and ``normalized_issues`` are covered up to the point where a delivery
is read. A configuration that names ``evidence_usage`` makes the sibling usage gate decide
without reading anything, and a record that denies retrieval makes it refuse there, so
every vector ends in a report built from the arguments. What follows the read -- the
validation of the delivery, the call of the installed validator, and the policy -- is
declared unreached as effectful. A value case names no value; capture stores what the
basis returns. A refusal case names the class reference and message it expects and, as
``guard``, the expression or statement of the stem the exception comes from. Comments say why
an input was chosen.
"""

from pathlib import Path

from tests._conformance_cases import Cases, obj

CASES = Cases("_qualified_packet")
INVALID = "stem.IntakeInvalid"
PROFILE = "qualified_context_packet/v1"
VALIDATOR = "llm-wiki-engine/6.2.0:context-packet-validation/v1"
UNSAFE = "unsafe_delivery_path"
PROFILE_CALL = "profile_for(config, record, normalized)"  # normalized_issues' call of the core profile


def analysis(**settings):
    return {"integrations": {"codebase_analysis": settings}}


# ----------------------------------------------------------------------------- constants
for name in ("PROFILE", "MAX_ENTRIES", "MAX_BYTES"):
    CASES.constant(name)
CASES.exclude("IntakeInvalid", "exception-class: every refusal vector of this stem raises it, and each records its attributes")

# ----------------------------------------------------------------------------- the directory readers
CASES.exclude("open_directory", "unencodable: returns a context manager, and its body opens the delivery directory")
CASES.exclude("observe_delivery", "effectful: opens the delivery directory and reads every entry's metadata; nothing is checked first")
CASES.exclude("capture_delivery", "effectful: observes the delivery directory and reads every member, up to three times")

# ----------------------------------------------------------------------------- profiles
CASES.value("profiles", "list")

# ----------------------------------------------------------------------------- artifact_relative
DIR_MISMATCH = "delivery_directory_mismatch"
OUTPUT_PORTABLE = ('portable_path(settings.get("output_dir", "sources/code_wikis"))')
OUTPUT_PREFIX = 'not output.startswith("sources/")'
EXPECTED_PORTABLE = "portable_path(f\"{output}/{safe_source_id(record['id'])}\")"
OUTPUT_MISMATCH = 'metadata.get("codebase_output_dir", expected) != expected'
RECORD_ID = "record['id']"


def out(directory):
    return analysis(output_dir=directory)


for slug, config, record in (
        ("default-directory", {}, {"id": "src-1"}),
        ("default-directory-with-empty-settings", analysis(), {"id": "src-1"}),
        ("custom-directory", out("sources/evidence/code"), {"id": "src-1"}),
        ("the-shortest-directory", out("sources/a"), {"id": "x"}),
        ("id-is-lowered", {}, {"id": "ABC"}),
        ("id-colon", {}, {"id": "a:b"}),
        ("id-slash-and-space", {}, {"id": "a/b c"}),
        ("id-runs-of-odd-characters", {}, {"id": "a!!!b###c"}),
        ("id-dash-dot", {}, {"id": "a-.b"}),
        ("id-with-dots-and-underscores", {}, {"id": "a.b_c"}),
        ("id-non-ascii", {}, {"id": "é"}),
        ("id-empty-becomes-source", {}, {"id": ""}),
        ("id-only-punctuation-becomes-source", {}, {"id": "!!!"}),
        ("metadata-directory-matches", {}, {"id": "src-1", "metadata": {"codebase_output_dir": "sources/code_wikis/src-1"}}),
        ("metadata-without-the-directory", {}, {"id": "src-1", "metadata": {"other": 1}}),
        ("metadata-none", {}, {"id": "src-1", "metadata": None}),
        ("metadata-a-string-is-ignored", {}, {"id": "src-1", "metadata": "codebase_output_dir"}),
        ("metadata-a-list-is-ignored", {}, {"id": "src-1", "metadata": [1]}),
        ("metadata-empty", {}, {"id": "src-1", "metadata": {}}),
        ("integrations-none", {"integrations": None}, {"id": "src-1"}),
        ("integrations-a-list", {"integrations": []}, {"id": "src-1"}),
        ("codebase-analysis-a-string", {"integrations": {"codebase_analysis": "x"}}, {"id": "src-1"}),
        ("codebase-analysis-none", {"integrations": {"codebase_analysis": None}}, {"id": "src-1"}),
        ("output-4094-characters", out("sources/" + "a" * 4086), {"id": "x"})):
    CASES.value("artifact_relative", slug, args=[config, record])
CASES.value("artifact_relative", "keyword-arguments", kwargs={"record": {"id": "k"}, "config": {}})
# The output directory is checked as a path first, then for its prefix, then with the id appended.
for slug, directory in (("none", None), ("empty", ""), ("a-number", 1), ("a-list", ["sources/a"]), ("a-leading-slash", "/sources/a"),
                        ("a-trailing-slash", "sources/a/"), ("a-hidden-part", "sources/.a"), ("a-parent-part", "sources/../a"),
                        ("a-reserved-part", "sources/con"), ("a-colon", "sources/a:b"), ("a-backslash", "sources\\a"),
                        ("4097-characters", "sources/" + "a" * 4089)):
    CASES.refusal("artifact_relative", f"output-{slug}", args=[out(directory), {"id": "x"}], raises=INVALID, message=UNSAFE,
                  guard=OUTPUT_PORTABLE)
for slug, directory in (("bare-sources", "sources"), ("another-root", "other/a"), ("upper-case-root", "Sources/a"),
                        ("root-without-a-slash-after", "sourcesx/a"), ("source-singular", "source/a"), ("nested-sources", "a/sources/b"),
                        ("a-name-with-no-root", "x")):
    CASES.refusal("artifact_relative", f"output-prefix-{slug}", args=[out(directory), {"id": "x"}], raises=INVALID, message=UNSAFE,
                  guard=OUTPUT_PREFIX)
# An id can make the full path unsafe although the directory is fine.
for slug, identifier in (("leading-dot", ".hidden"), ("trailing-dot", "a."), ("reserved-name", "con"), ("reserved-name-upper", "CON"),
                         ("reserved-name-with-extension", "nul.txt"), ("reserved-com", "com1"), ("reserved-lpt", "LPT9.x"),
                         ("only-dots", "..")):
    CASES.refusal("artifact_relative", f"id-{slug}", args=[{}, {"id": identifier}], raises=INVALID, message=UNSAFE,
                  guard=EXPECTED_PORTABLE)
CASES.refusal("artifact_relative", "full-path-4097-characters", args=[out("sources/" + "a" * 4087), {"id": "x"}], raises=INVALID,
              message=UNSAFE, guard=EXPECTED_PORTABLE)
CASES.refusal("artifact_relative", "full-path-4098-characters", args=[out("sources/" + "a" * 4088), {"id": "x"}], raises=INVALID,
              message=UNSAFE, guard=EXPECTED_PORTABLE)
for slug, value in (("another-directory", "sources/code_wikis/other"), ("none", None), ("empty", ""), ("a-number", 1),
                    ("a-list", ["sources/code_wikis/src-1"]), ("trailing-slash", "sources/code_wikis/src-1/"),
                    ("upper-case", "SOURCES/code_wikis/src-1"), ("the-output-directory-only", "sources/code_wikis")):
    CASES.refusal("artifact_relative", f"metadata-directory-{slug}", args=[{}, {"id": "src-1", "metadata": {"codebase_output_dir": value}}],
                  raises=INVALID, message=DIR_MISMATCH, guard=OUTPUT_MISMATCH)
CASES.refusal("artifact_relative", "no-id", args=[{}, {}], raises="builtins.KeyError", message="'id'", guard=RECORD_ID)
CASES.refusal("artifact_relative", "id-is-a-number", args=[{}, {"id": 1}], raises="builtins.AttributeError",
              message="'int' object has no attribute 'lower'", guard="safe_source_id(record['id'])")
CASES.refusal("artifact_relative", "id-is-none", args=[{}, {"id": None}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'lower'", guard="safe_source_id(record['id'])")
CASES.refusal("artifact_relative", "record-is-a-list", args=[{}, []], raises="builtins.TypeError",
              message="list indices must be integers or slices, not str", guard=RECORD_ID)
CASES.refusal("artifact_relative", "config-is-a-list", args=[[], {"id": "x"}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=("config.get(\"integrations\")", 1))
CASES.refusal("artifact_relative", "missing-id-with-a-metadata-directory", args=[{}, {"metadata": {"codebase_output_dir": "sources/code_wikis/x"}}],
              raises="builtins.KeyError", message="'id'", guard=RECORD_ID)
CASES.refusal("artifact_relative", "unsafe-directory-before-missing-id", args=[out(1), {}], raises=INVALID, message=UNSAFE,
              guard=OUTPUT_PORTABLE)

# ----------------------------------------------------------------------------- validator_refusal
CASES.value("validator_refusal", "reason-only", args=[obj("PacketValidatorUnavailable", reason="packet_validator_missing")])
for slug, fields in (
        ("installed-version", {"installed": "6.1.1"}), ("detail", {"detail": "the files differ"}),
        ("remedy", {"remedy": "Restart the process."}),
        ("installed-and-detail", {"installed": "6.1.1", "detail": "d"}),
        ("everything", {"installed": "6.2.0", "detail": "d", "remedy": "r"}),
        ("empty-installed-is-not-reported", {"installed": ""}), ("empty-detail-is-not-reported", {"detail": ""}),
        ("empty-remedy-falls-back-to-the-install-instruction", {"remedy": ""}),
        ("none-everywhere", {"installed": None, "detail": None, "remedy": None}),
        ("version-mismatch-reason", {"reason": "packet_validator_version_mismatch", "installed": "6.1.1"}),
        ("code-mismatch-reason", {"reason": "packet_validator_code_mismatch", "installed": "6.2.0", "detail": "x", "remedy": "y"}),
        ("non-ascii-and-surrogate", {"installed": "é", "detail": "\ud800", "remedy": "\r\n"}),
        ("empty-reason", {"reason": ""})):
    CASES.value("validator_refusal", slug, args=[obj("PacketValidatorUnavailable", **{"reason": "packet_validator_missing", **fields})])
CASES.value("validator_refusal", "keyword-argument", kwargs={"exc": obj("PacketValidatorUnavailable", reason="r")})
CASES.refusal("validator_refusal", "an-exception-without-the-attributes", args=[ValueError("x")], raises="builtins.AttributeError",
              message="'ValueError' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))
CASES.refusal("validator_refusal", "not-an-exception", args=[None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))
CASES.refusal("validator_refusal", "the-other-packet-exception", args=[obj("PacketInvalid", code="c")], raises="builtins.AttributeError",
              message="'PacketInvalid' object has no attribute 'installed'", guard=("exc.installed", 2), backstop=("exc.installed", 1))

# ----------------------------------------------------------------------------- inspect_packet
# A configuration naming ``evidence_usage`` lets the sibling usage gate decide without reading
# anything, and a record that denies retrieval makes it refuse, so these vectors end in a report.
HOST = {"evidence_usage": {"state_id": "host"}}
DENIED = {"retrieval_eligible": False}
ROOT = Path("conformance-root-that-is-never-read")


def host(**settings):
    return {**HOST, "integrations": {"codebase_analysis": {"intake_profile": PROFILE, **settings}}}


def arch(**fields):
    return {"id": "src-1", "kind": "codebase_architecture", "metadata": {**DENIED}, **fields}


def refused_report(reason, source="src-1"):
    return {"profile": PROFILE, "validator": VALIDATOR, "source_id": source, "valid": False, "delivery_integrity": "not_validated",
            "native_validation": None, "host_reconciliation": {"state": "unevaluated", "reason": "no-live-source-or-trusted-reconciliation"},
            "worker_authentication": "not_established", "network_io_executed": False, "reason": reason}


UNREADABLE = "delivery_unreadable_or_invalid"
BEYOND = "effectful: the lines that follow read the delivery or run the installed validator, so the guard is not removed"
CASES.value("inspect_packet", "profile-not-enabled", args=[ROOT, {}, {"id": "src-1"}])
CASES.value("inspect_packet", "profile-not-enabled-for-another-kind", args=[ROOT, host(), {"id": "src-1", "kind": "document"}])
CASES.value("inspect_packet", "profile-conflicting", args=[ROOT, host(intake_profile="other"), arch()])
CASES.value("inspect_packet", "profile-conflicting-in-the-metadata", args=[ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": "other"}}])
CASES.value("inspect_packet", "keyword-arguments", kwargs={"record": {"id": "k"}, "config": {}, "root": ROOT})
CASES.value("inspect_packet", "root-is-not-used-before-the-read", args=[None, {}, {"id": "src-1"}])
CASES.value("inspect_packet", "no-id-in-the-report", args=[ROOT, {}, {}])
# The raw snapshot's own flag is honoured only when it is exactly False.
for slug, intake in (("false", {"bounded": False}), ("false-with-other-fields", {"bounded": False, "files": 3})):
    CASES.value("inspect_packet", f"raw-snapshot-{slug}", args=[ROOT, host(), arch(metadata={"codebase_intake": intake})])
for slug, intake in (("true", {"bounded": True}), ("missing", {}), ("none", {"bounded": None}), ("zero", {"bounded": 0}),
                     ("empty-string", {"bounded": ""}), ("a-string", {"bounded": "false"}), ("not-a-dict", "bounded"),
                     ("a-list", [False]), ("none-intake", None), ("a-number", 0)):
    CASES.value("inspect_packet", f"raw-snapshot-{slug}-goes-on", args=[ROOT, host(), arch(metadata={"codebase_intake": intake, **DENIED})])
CASES.value("inspect_packet", "raw-snapshot-bound-comes-before-the-directory-check", args=[
    ROOT, host(output_dir="other/x"), arch(metadata={"codebase_intake": {"bounded": False}})])
CASES.value("inspect_packet", "profile-check-comes-before-the-raw-snapshot-check", args=[
    ROOT, {}, {"id": "src-1", "metadata": {"codebase_intake": {"bounded": False}}}])
# The delivery directory is worked out before anything is read.
for slug, settings in (("another-root", {"output_dir": "other/x"}), ("bare-root", {"output_dir": "sources"}), ("hidden", {"output_dir": "sources/.x"}),
                       ("none", {"output_dir": None}), ("a-number", {"output_dir": 7})):
    CASES.value("inspect_packet", f"output-directory-{slug}", args=[ROOT, host(**settings), arch()])
CASES.value("inspect_packet", "directory-mismatch", args=[ROOT, host(), arch(metadata={"codebase_output_dir": "sources/elsewhere", **DENIED})])
CASES.value("inspect_packet", "reserved-name-id", args=[ROOT, host(), arch(id="con")])
CASES.value("inspect_packet", "id-with-a-leading-dot", args=[ROOT, host(), arch(id=".x")])
CASES.value("inspect_packet", "metadata-none-is-an-empty-mapping", args=[ROOT, host(), arch(metadata=None, retrieval_eligible=False)])
CASES.value("inspect_packet", "no-id-is-unreadable", args=[ROOT, host(), {"kind": "codebase_architecture", "metadata": {**DENIED}}])
CASES.value("inspect_packet", "id-a-number-is-unreadable", args=[ROOT, host(), arch(id=5)])
CASES.value("inspect_packet", "config-none-is-unreadable", args=[ROOT, None, {"id": "src-1"}])
CASES.value("inspect_packet", "config-a-list-is-unreadable", args=[ROOT, [], {"id": "src-1"}])
CASES.value("inspect_packet", "metadata-a-string-is-unreadable", args=[ROOT, host(), {"id": "src-1", "kind": "codebase_architecture", "metadata": "x"}])
CASES.value("inspect_packet", "metadata-a-list-is-unreadable", args=[ROOT, host(), {"id": "src-1", "kind": "codebase_architecture", "metadata": ["x"]}])
CASES.value("inspect_packet", "integrations-a-list-is-not-enabled", args=[ROOT, {"integrations": []}, arch()])
CASES.refusal("inspect_packet", "record-is-a-list", args=[ROOT, {}, []], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard='record.get("id")', beyond=BEYOND)
CASES.refusal("inspect_packet", "record-is-none", args=[ROOT, {}, None], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard='record.get("id")', beyond=BEYOND)
# The usage gate refuses before any read. Each of its reasons is reported as it is.
for slug, fields in (("denied-in-the-metadata", {}), ("denied-at-the-top", {"retrieval_eligible": False, "metadata": {}}),
                     ("not-a-boolean", {"metadata": {"retrieval_eligible": "yes"}}), ("a-number", {"metadata": {"retrieval_eligible": 1}}),
                     ("none", {"metadata": {"retrieval_eligible": None}}),
                     ("bad-revision-claim", {"metadata": {"usage_revision_id": "x", **DENIED}}),
                     ("policy-label", {"metadata": {"usage_policy": {}}}),
                     ("denied-in-the-provenance", {"metadata": {}, "provenance": {"retrieval_eligible": False}}),
                     ("conflicting-revisions", {"metadata": {"usage_revision_id": "sha256:" + "a" * 64}, "usage_revision_id": "sha256:" + "b" * 64})):
    CASES.value("inspect_packet", f"usage-{slug}", args=[ROOT, host(), arch(**fields)])
CASES.value("inspect_packet", "usage-denial-through-the-metadata-profile", args=[
    ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE, **DENIED}}])
CASES.value("inspect_packet", "usage-denial-with-a-custom-output-directory", args=[ROOT, host(output_dir="sources/x/y"), arch()])
CASES.value("inspect_packet", "usage-denial-with-the-live-reconciliation-setting", args=[ROOT, host(require_live_reconciliation=True), arch()])

# What follows the read of the delivery.
AFTER_READ = "effectful: reached only with the delivery's files, which are read from the workspace or the delivery directory"
for fragment in ("if files is None:",
                 "manifest, packet_path = validate_delivery(files, record[\"id\"])",
                 "report[\"delivery_integrity\"] = \"valid\"",
                 "report[\"delivery_manifest\"] = {",
                 "data = files[packet_path]",
                 "report[\"original\"] = {",
                 "validation = validate_context_packet(data)",
                 "payload = validation.packet.to_payload()",
                 "omitted = []",
                 "if \"content\" in payload[\"response\"]:",
                 "report.update(valid=True,",
                 "settings = (config.get(\"integrations\") or {}).get(\"codebase_analysis\") or {}",
                 "required = settings.get(\"require_live_reconciliation\", False)",
                 "if type(required) is not bool:",
                 "report[\"policy_satisfied\"] = not required",
                 "report[\"policy_reason\"] = \"live_reconciliation_required\" if required else \"structural_intake_accepted\"",
                 "report[\"reason\"] = exc.code"):
    CASES.unreached(fragment, AFTER_READ)

# ----------------------------------------------------------------------------- normalized_issues
# The profile is decided first, then a missing root, then the report is built again and compared with
# the stored one; a report that is not valid names its own reason.
DENIAL_REPORT = refused_report("usage_permission_denied")
CASES.value("normalized_issues", "no-profile", args=[ROOT, {}, {"id": "src-1"}, {}])
CASES.value("normalized_issues", "no-profile-and-no-root", args=[None, {}, {"id": "src-1"}, {}])
CASES.value("normalized_issues", "no-profile-with-an-unrelated-section", args=[ROOT, {}, {"id": "src-1"}, {"qualified_context": None}])
CASES.value("normalized_issues", "keyword-arguments", kwargs={"normalized": {}, "record": {}, "config": {}, "root": None})
CASES.value("normalized_issues", "conflicting-profile", args=[ROOT, host(intake_profile="other"), arch(), {}])
CASES.value("normalized_issues", "conflicting-profile-without-a-root", args=[None, host(intake_profile="other"), arch(), {}])
CASES.value("normalized_issues", "conflicting-profile-in-the-normalized-record", args=[ROOT, {}, {"id": "src-1"}, {"qualified_context": {"profile": "other"}}])
CASES.value("normalized_issues", "no-root-from-the-configuration", args=[None, host(), arch(), {}])
CASES.value("normalized_issues", "no-root-from-the-metadata", args=[None, {}, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE}}, {}])
CASES.value("normalized_issues", "no-root-from-the-normalized-record", args=[None, {}, {"id": "src-1"}, {"qualified_context": {"profile": PROFILE}}])
CASES.value("normalized_issues", "stored-report-missing", args=[ROOT, host(), arch(), {}])
CASES.value("normalized_issues", "stored-report-none", args=[ROOT, host(), arch(), {"qualified_context": None}])
CASES.value("normalized_issues", "stored-report-empty", args=[ROOT, host(), arch(), {"qualified_context": {}}])
CASES.value("normalized_issues", "stored-report-of-another-reason", args=[ROOT, host(), arch(), {"qualified_context": refused_report("raw_snapshot_bound_exceeded")}])
CASES.value("normalized_issues", "stored-report-of-another-source", args=[ROOT, host(), arch(), {"qualified_context": refused_report("usage_permission_denied", "src-2")}])
CASES.value("normalized_issues", "stored-report-claims-validity", args=[ROOT, host(), arch(), {"qualified_context": {**DENIAL_REPORT, "valid": True}}])
CASES.value("normalized_issues", "stored-report-has-an-extra-field", args=[ROOT, host(), arch(), {"qualified_context": {**DENIAL_REPORT, "extra": 1}}])
CASES.value("normalized_issues", "stored-report-lacks-a-field", args=[ROOT, host(), arch(), {"qualified_context": {k: v for k, v in DENIAL_REPORT.items() if k != "reason"}}])
CASES.value("normalized_issues", "stored-report-is-a-string", args=[ROOT, host(), arch(), {"qualified_context": "x"}])
CASES.value("normalized_issues", "stored-report-matches-an-invalid-report", args=[ROOT, host(), arch(), {"qualified_context": DENIAL_REPORT}])
CASES.value("normalized_issues", "stored-report-matches-an-invalid-report-with-reordered-keys", args=[
    ROOT, host(), arch(), {"qualified_context": dict(reversed(list(DENIAL_REPORT.items())))}])
CASES.value("normalized_issues", "stored-report-matches-when-the-profile-is-in-the-metadata", args=[
    ROOT, HOST, {"id": "src-1", "metadata": {"codebase_intake_profile": PROFILE, **DENIED}}, {"qualified_context": DENIAL_REPORT}])
CASES.value("normalized_issues", "stored-report-matches-a-bound-report", args=[
    ROOT, host(), arch(metadata={"codebase_intake": {"bounded": False}}), {"qualified_context": refused_report("raw_snapshot_bound_exceeded")}])
CASES.value("normalized_issues", "stored-report-matches-a-directory-mismatch", args=[
    ROOT, host(), arch(metadata={"codebase_output_dir": "sources/x", **DENIED}), {"qualified_context": refused_report("delivery_directory_mismatch")}])
CASES.value("normalized_issues", "stored-report-matches-an-unreadable-record", args=[
    ROOT, host(), {"kind": "codebase_architecture", "metadata": {**DENIED}}, {"qualified_context": {
        **refused_report(UNREADABLE, None)}}])
# The profile is declared only by the normalized record, so the delivery is then not enabled for the report.
CASES.value("normalized_issues", "stored-report-of-a-profile-that-is-not-enabled", args=[
    ROOT, {}, {"id": "src-1"}, {"qualified_context": {"profile": PROFILE, **{k: v for k, v in refused_report("intake_profile_not_enabled").items() if k != "profile"}}}])
CASES.refusal("normalized_issues", "config-is-none", args=[ROOT, None, {"id": "src-1"}, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROFILE_CALL, beyond=BEYOND)
CASES.refusal("normalized_issues", "record-is-none", args=[ROOT, {}, None, {}], raises="builtins.AttributeError",
              message="'NoneType' object has no attribute 'get'", guard=PROFILE_CALL, beyond=BEYOND)
CASES.refusal("normalized_issues", "normalized-is-none", args=[ROOT, host(), arch(), None],
              raises="builtins.AttributeError", message="'NoneType' object has no attribute 'get'", guard='normalized.get("qualified_context")', beyond=BEYOND)
CASES.refusal("normalized_issues", "record-is-a-list-when-the-report-is-built", args=[ROOT, host(), [], {}], raises="builtins.AttributeError",
              message="'list' object has no attribute 'get'", guard=PROFILE_CALL, beyond=BEYOND)
AFTER_REPORT = "effectful: reached only with a report whose delivery was read, validated and checked by the installed validator"
CASES.unreached(("return [str(exc)]", 2), "effectful: raised only by the installed validator's check, which follows the read of the delivery")
CASES.unreached('if not report["policy_satisfied"]:', AFTER_REPORT)
CASES.unreached(("return []", 2), AFTER_REPORT)

CASES.exclude("profile_for", "defined-in: _core_records")
CASES.exclude("VALIDATOR", "defined-in: _core_packets")
CASES.exclude("SUPERSEDED_VALIDATORS", "defined-in: _core_packets")
CASES.exclude("MANIFEST", "defined-in: _core_packets")
CASES.exclude("MAX_FILES", "defined-in: _core_packets")
CASES.exclude("MAX_DEPTH", "defined-in: _core_packets")
CASES.exclude("portable_path", "defined-in: _core_packets")
CASES.exclude("strict_json", "defined-in: _core_packets")
CASES.exclude("validate_delivery", "defined-in: _core_packets")

# ----------------------------------------------------------------------------- ledger
# profile_for is _core_records.packet_profile_for; its cases went there under that name, with the same slugs.
RENAMED = "renamed packet_profile_for in _core_records, whose vectors cover it under that name with the same slugs"
for vector_id in (
    "profile_for:nothing-declared",
    "profile_for:codebase-setting-of-an-architecture",
    "profile_for:metadata-declaration",
    "profile_for:both-declare-the-profile",
    "profile_for:codebase-setting-of-another-kind-is-ignored",
    "profile_for:codebase-setting-without-a-kind-is-ignored",
    "profile_for:codebase-setting-of-another-kind-and-a-valid-metadata",
    "profile_for:architecture-without-the-setting",
    "profile_for:architecture-with-no-integrations",
    "profile_for:metadata-none",
    "profile_for:metadata-empty-dict",
    "profile_for:metadata-empty-list",
    "profile_for:metadata-a-string",
    "profile_for:metadata-a-list-is-not-searched",
    "profile_for:metadata-a-string-beside-a-codebase-setting",
    "profile_for:integrations-none",
    "profile_for:integrations-a-list",
    "profile_for:integrations-a-string",
    "profile_for:integrations-a-dict-of-the-wrong-shape",
    "profile_for:codebase-analysis-a-list",
    "profile_for:codebase-analysis-none",
    "profile_for:codebase-analysis-empty",
    "profile_for:keyword-arguments",
    "profile_for:normalized-report-profile",
    "profile_for:normalized-without-the-section",
    "profile_for:normalized-section-none",
    "profile_for:normalized-is-an-empty-list",
    "profile_for:normalized-is-none",
    "profile_for:all-three-sources-agree",
    "profile_for:conflict-codebase-setting",
    "profile_for:conflict-codebase-setting-none",
    "profile_for:conflict-codebase-setting-is-compared-exactly",
    "profile_for:conflict-codebase-setting-case",
    "profile_for:conflict-codebase-setting-a-list",
    "profile_for:conflict-metadata",
    "profile_for:conflict-metadata-none",
    "profile_for:conflict-metadata-empty-string",
    "profile_for:conflict-metadata-a-number",
    "profile_for:conflict-normalized-profile",
    "profile_for:conflict-normalized-report-without-a-profile",
    "profile_for:conflict-normalized-report-not-a-dict",
    "profile_for:conflict-normalized-report-a-list",
    "profile_for:conflict-normalized-report-false",
    "profile_for:conflict-normalized-report-empty-dict",
    "profile_for:conflict-codebase-wrong-metadata-valid",
    "profile_for:conflict-codebase-valid-metadata-wrong",
    "profile_for:conflict-metadata-valid-normalized-wrong",
    "profile_for:conflict-normalized-valid-last-wrong",
    "profile_for:record-is-a-list",
    "profile_for:record-is-none",
    "profile_for:config-is-a-list",
    "profile_for:config-is-none",
    "profile_for:normalized-is-a-list-with-the-name",
    "profile_for:normalized-is-a-number",
    "profile_for:normalized-is-a-string-with-the-name",
    "profile_for:conflict-metadata-a-dict",
):
    CASES.retire(vector_id, RENAMED)
MOVED_GUARD = ("guards changed when code moved to _core_records: the guard named a line that moved, and now names this "
               "stem's call of the core profile function")
RENUMBERED = ("guards changed when code moved to _core_records: text before the guard moved out, so its occurrence "
              "number changed")
CASES.restate("normalized_issues:config-is-none", MOVED_GUARD + "; guards were [[\"config.get(\\\"integrations\\\")\", 1]]")
CASES.restate("normalized_issues:record-is-none", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]")
CASES.restate("normalized_issues:record-is-a-list-when-the-report-is-built", MOVED_GUARD + "; guards were [[\"record.get(\\\"metadata\\\")\", 1]]")
CASES.restate("artifact_relative:config-is-a-list", RENUMBERED + "; guards were [[\"config.get(\\\"integrations\\\")\", 2]]")
# The delivery checks moved to _core_packets; their cases went there with the same ids.
MOVED = "moved to _core_packets with the code it covers"
for vector_id in (
    "VALIDATOR:value",
    "SUPERSEDED_VALIDATORS:value",
    "MANIFEST:value",
    "MAX_FILES:value",
    "MAX_DEPTH:value",
    "portable_path:one-letter",
    "portable_path:nested",
    "portable_path:spaces-inside",
    "portable_path:dash-underscore-digits",
    "portable_path:non-ascii",
    "portable_path:emoji",
    "portable_path:lone-surrogate",
    "portable_path:two-dots-inside",
    "portable_path:tilde-and-plus-and-equals",
    "portable_path:hash-percent-at",
    "portable_path:brackets-braces-parens",
    "portable_path:comma-semicolon-quote",
    "portable_path:exclamation-ampersand-caret",
    "portable_path:the-first-printable-character",
    "portable_path:the-last-ascii-character-before-delete",
    "portable_path:the-first-non-control-above-delete",
    "portable_path:latin-one-no-break-space",
    "portable_path:com-zero",
    "portable_path:com-ten",
    "portable_path:lpt-zero",
    "portable_path:console",
    "portable_path:prefixed-reserved-name",
    "portable_path:reserved-name-with-a-suffix-letter",
    "portable_path:reserved-name-inside-a-longer-first-part",
    "portable_path:reserved-name-as-a-directory-prefix-in-a-longer-name",
    "portable_path:leading-space-before-a-reserved-name",
    "portable_path:com-one-with-a-letter-after",
    "portable_path:hidden-in-the-middle-of-a-name",
    "portable_path:manifest-name",
    "portable_path:4096-characters",
    "portable_path:keyword-argument",
    "portable_path:type-none",
    "portable_path:type-int",
    "portable_path:type-zero",
    "portable_path:type-true",
    "portable_path:type-false",
    "portable_path:type-float",
    "portable_path:type-bytes",
    "portable_path:type-bytearray",
    "portable_path:type-list",
    "portable_path:type-tuple",
    "portable_path:type-dict",
    "portable_path:type-empty-list",
    "portable_path:type-path",
    "portable_path:type-set",
    "portable_path:empty",
    "portable_path:4097-characters",
    "portable_path:very-long-in-parts",
    "portable_path:empty-part-leading-slash",
    "portable_path:empty-part-trailing-slash",
    "portable_path:empty-part-double-slash",
    "portable_path:empty-part-only-a-slash",
    "portable_path:empty-part-two-slashes",
    "portable_path:dot-hidden-file",
    "portable_path:dot-current-directory",
    "portable_path:dot-parent-directory",
    "portable_path:dot-single-dot",
    "portable_path:dot-hidden-last-part",
    "portable_path:dot-hidden-first-part",
    "portable_path:dot-only-dots",
    "portable_path:end-trailing-dot",
    "portable_path:end-trailing-dot-in-the-middle",
    "portable_path:end-trailing-space",
    "portable_path:end-trailing-space-in-the-middle",
    "portable_path:end-trailing-dot-after-extension",
    "portable_path:end-trailing-space-last",
    "portable_path:character-backslash",
    "portable_path:character-backslash-alone",
    "portable_path:character-colon",
    "portable_path:character-colon-alone",
    "portable_path:character-less-than",
    "portable_path:character-less-than-alone",
    "portable_path:character-greater-than",
    "portable_path:character-greater-than-alone",
    "portable_path:character-double-quote",
    "portable_path:character-double-quote-alone",
    "portable_path:character-pipe",
    "portable_path:character-pipe-alone",
    "portable_path:character-question-mark",
    "portable_path:character-question-mark-alone",
    "portable_path:character-asterisk",
    "portable_path:character-asterisk-alone",
    "portable_path:control-nul",
    "portable_path:control-start-of-heading",
    "portable_path:control-tab",
    "portable_path:control-lf",
    "portable_path:control-vertical-tab",
    "portable_path:control-form-feed",
    "portable_path:control-cr",
    "portable_path:control-escape",
    "portable_path:control-unit-separator",
    "portable_path:control-crlf",
    "portable_path:control-trailing-lf",
    "portable_path:delete",
    "portable_path:reserved-con",
    "portable_path:reserved-upper",
    "portable_path:reserved-mixed-case",
    "portable_path:reserved-prn",
    "portable_path:reserved-aux",
    "portable_path:reserved-nul",
    "portable_path:reserved-com1",
    "portable_path:reserved-com9",
    "portable_path:reserved-com5-upper",
    "portable_path:reserved-lpt1",
    "portable_path:reserved-lpt9",
    "portable_path:reserved-lpt3-mixed",
    "portable_path:reserved-with-an-extension",
    "portable_path:reserved-with-a-long-extension",
    "portable_path:reserved-with-an-empty-extension-then-text",
    "portable_path:reserved-with-an-extension-of-dots",
    "portable_path:reserved-in-a-directory",
    "portable_path:reserved-as-a-directory",
    "portable_path:reserved-in-the-middle",
    "portable_path:reserved-com-with-an-extension",
    "portable_path:reserved-extension-with-a-space",
    "portable_path:reserved-extension-with-non-ascii",
    "portable_path:reserved-extension-with-a-dash",
    "strict_json:object",
    "strict_json:empty-object",
    "strict_json:empty-array",
    "strict_json:array",
    "strict_json:string",
    "strict_json:integer",
    "strict_json:negative-zero",
    "strict_json:float-negative-zero",
    "strict_json:float",
    "strict_json:true",
    "strict_json:null",
    "strict_json:padded-with-whitespace",
    "strict_json:overflowing-float-is-infinity",
    "strict_json:huge-exponent-negative",
    "strict_json:tiny-float",
    "strict_json:big-integer",
    "strict_json:integer-4300-digits",
    "strict_json:keys-keep-their-order",
    "strict_json:same-key-in-sibling-objects",
    "strict_json:keys-differing-in-case",
    "strict_json:non-ascii-text",
    "strict_json:escaped-text",
    "strict_json:escaped-lone-surrogate",
    "strict_json:escaped-surrogate-pair",
    "strict_json:raw-astral-character",
    "strict_json:bytearray-input",
    "strict_json:nan-as-a-string",
    "strict_json:nan-as-a-key",
    "strict_json:depth-limit-lists",
    "strict_json:depth-limit-dicts",
    "strict_json:depth-limit-mixed",
    "strict_json:depth-limit-empty-containers",
    "strict_json:object-with-nested-containers-at-depth",
    "strict_json:wide-and-shallow",
    "strict_json:keyword-argument",
    "strict_json:node-limit-plus-one",
    "strict_json:parser-recursion-lists",
    "strict_json:invalid-empty",
    "strict_json:invalid-whitespace-only",
    "strict_json:invalid-truncated-object",
    "strict_json:invalid-unterminated-string",
    "strict_json:invalid-trailing-comma",
    "strict_json:invalid-single-quotes",
    "strict_json:invalid-two-values",
    "strict_json:invalid-trailing-text",
    "strict_json:invalid-leading-zero",
    "strict_json:invalid-bare-word",
    "strict_json:invalid-capital-true",
    "strict_json:invalid-comment",
    "strict_json:invalid-unquoted-key",
    "strict_json:invalid-plus-sign",
    "strict_json:invalid-hex-number",
    "strict_json:invalid-lone-minus",
    "strict_json:invalid-raw-control-in-string",
    "strict_json:invalid-raw-tab-in-string",
    "strict_json:invalid-bad-escape",
    "strict_json:invalid-short-unicode-escape",
    "strict_json:invalid-byte-order-mark",
    "strict_json:invalid-integer-4301-digits",
    "strict_json:invalid-lone-open-bracket",
    "strict_json:invalid-only-a-comma",
    "strict_json:invalid-array-without-commas",
    "strict_json:invalid-colon-without-a-key",
    "strict_json:undecodable-invalid-start-byte",
    "strict_json:undecodable-truncated-sequence",
    "strict_json:undecodable-overlong-nul",
    "strict_json:undecodable-encoded-surrogate",
    "strict_json:undecodable-latin-one-text",
    "strict_json:undecodable-utf-16-text",
    "strict_json:undecodable-continuation-byte-alone",
    "strict_json:undecodable-beyond-unicode",
    "strict_json:duplicate-top-level",
    "strict_json:duplicate-same-value",
    "strict_json:duplicate-nested",
    "strict_json:duplicate-inside-an-array",
    "strict_json:duplicate-deep",
    "strict_json:duplicate-escaped-spelling",
    "strict_json:duplicate-empty-key",
    "strict_json:duplicate-three-times",
    "strict_json:nonfinite-nan",
    "strict_json:nonfinite-infinity",
    "strict_json:nonfinite-negative-infinity",
    "strict_json:nonfinite-nan-in-an-array",
    "strict_json:nonfinite-infinity-in-an-object",
    "strict_json:nonfinite-nested-negative-infinity",
    "strict_json:argument-string",
    "strict_json:argument-none",
    "strict_json:argument-int",
    "strict_json:argument-list",
    "strict_json:argument-dict",
    "validate_delivery:minimal-delivery",
    "validate_delivery:keyword-arguments",
    "validate_delivery:extra-manifest-fields-are-kept",
    "validate_delivery:another-source-id",
    "validate_delivery:source-id-absent-from-the-manifest-and-none",
    "validate_delivery:padded-provenance-text",
    "validate_delivery:several-arguments",
    "validate_delivery:producer-with-extra-fields",
    "validate_delivery:invocation-with-extra-fields",
    "validate_delivery:three-nested-members",
    "validate_delivery:members-declared-in-any-order",
    "validate_delivery:delivery-of-a-v1-packet",
    "validate_delivery:delivery-of-a-v2-packet",
    "validate_delivery:delivery-of-a-v2-packet-with-markdown-content",
    "validate_delivery:delivery-of-a-packet-the-validator-refuses",
    "validate_delivery:packet-changed-by-one-byte-after-it-was-summed",
    "validate_delivery:packet-with-a-lf-added-after-it-was-summed",
    "validate_delivery:packet-is-a-nested-member",
    "validate_delivery:member-with-non-ascii-bytes",
    "validate_delivery:member-is-a-bytearray",
    "validate_delivery:files-128-entries",
    "validate_delivery:no-files-at-all",
    "validate_delivery:only-the-packet",
    "validate_delivery:manifest-named-with-another-case",
    "validate_delivery:manifest-invalid-json",
    "validate_delivery:manifest-empty",
    "validate_delivery:manifest-duplicate-key",
    "validate_delivery:manifest-nan",
    "validate_delivery:manifest-undecodable",
    "validate_delivery:manifest-is-array",
    "validate_delivery:manifest-is-string",
    "validate_delivery:manifest-is-number",
    "validate_delivery:manifest-is-null",
    "validate_delivery:manifest-is-true",
    "validate_delivery:manifest-is-empty-array-of-manifests",
    "validate_delivery:manifest-is-a-string",
    "validate_delivery:files-is-none",
    "validate_delivery:schema-missing",
    "validate_delivery:schema-two",
    "validate_delivery:schema-number",
    "validate_delivery:schema-float",
    "validate_delivery:schema-true",
    "validate_delivery:kind-missing",
    "validate_delivery:kind-other",
    "validate_delivery:kind-case",
    "validate_delivery:source-other",
    "validate_delivery:source-case",
    "validate_delivery:source-none-against-a-source",
    "validate_delivery:source-missing-against-a-source",
    "validate_delivery:source-argument-differs",
    "validate_delivery:source-argument-is-none-and-the-manifest-names-one",
    "validate_delivery:profile-missing",
    "validate_delivery:profile-other",
    "validate_delivery:profile-padded",
    "validate_delivery:profile-previous-version",
    "validate_delivery:manifest-checks-come-before-the-provenance-checks",
    "validate_delivery:manifest-checks-come-before-the-members-checks",
    "validate_delivery:generated-at-missing",
    "validate_delivery:generated-at-a-number",
    "validate_delivery:generated-at-blank-empty",
    "validate_delivery:generated-at-blank-tab-and-newline",
    "validate_delivery:generated-at-blank-no-break-space",
    "validate_delivery:producer-missing",
    "validate_delivery:producer-a-string",
    "validate_delivery:producer-fields-no-name",
    "validate_delivery:producer-fields-no-version",
    "validate_delivery:producer-fields-blank-version",
    "validate_delivery:producer-fields-name-a-number",
    "validate_delivery:producer-fields-version-none",
    "validate_delivery:invocation-missing",
    "validate_delivery:invocation-a-list",
    "validate_delivery:executed-by-missing",
    "validate_delivery:executed-by-other",
    "validate_delivery:executed-by-case",
    "validate_delivery:argv-missing",
    "validate_delivery:argv-none",
    "validate_delivery:argv-a-string",
    "validate_delivery:argv-empty",
    "validate_delivery:argv-item-a-number",
    "validate_delivery:argv-item-blank",
    "validate_delivery:argv-item-second-blank",
    "validate_delivery:argv-item-second-a-number",
    "validate_delivery:plugins-enabled-true",
    "validate_delivery:plugins-enabled-missing",
    "validate_delivery:plugins-enabled-zero",
    "validate_delivery:hooks-enabled-true",
    "validate_delivery:hooks-enabled-missing",
    "validate_delivery:hooks-enabled-zero",
    "validate_delivery:network-access-true",
    "validate_delivery:network-access-missing",
    "validate_delivery:network-access-zero",
    "validate_delivery:provenance-comes-before-the-members-checks",
    "validate_delivery:provenance-type-error-order-producer-before-invocation",
    "validate_delivery:files-missing",
    "validate_delivery:files-none",
    "validate_delivery:files-a-dict",
    "validate_delivery:files-a-string",
    "validate_delivery:files-a-tuple-like",
    "validate_delivery:files-empty",
    "validate_delivery:files-129-entries",
    "validate_delivery:member-none",
    "validate_delivery:member-a-string",
    "validate_delivery:member-after-a-valid-one-is-not-an-object",
    "validate_delivery:member-path-missing",
    "validate_delivery:member-path-empty",
    "validate_delivery:member-path-absolute",
    "validate_delivery:member-path-hidden",
    "validate_delivery:member-path-reserved",
    "validate_delivery:member-path-4097-characters",
    "validate_delivery:member-path-unsafe-before-the-other-fields",
    "validate_delivery:member-is-the-manifest",
    "validate_delivery:member-is-the-manifest-first-and-alone",
    "validate_delivery:member-listed-twice",
    "validate_delivery:member-listed-twice-not-adjacent",
    "validate_delivery:member-not-among-the-files",
    "validate_delivery:member-path-differs-in-case",
    "validate_delivery:an-absent-member-before-a-bad-checksum",
    "validate_delivery:a-bad-checksum-before-an-absent-member",
    "validate_delivery:a-duplicate-before-a-bad-checksum",
    "validate_delivery:size-missing",
    "validate_delivery:size-none",
    "validate_delivery:size-a-string",
    "validate_delivery:size-a-float",
    "validate_delivery:size-true",
    "validate_delivery:size-false",
    "validate_delivery:size-true-for-a-one-byte-member",
    "validate_delivery:size-false-for-an-empty-member",
    "validate_delivery:size-one-more",
    "validate_delivery:size-one-less",
    "validate_delivery:size-zero",
    "validate_delivery:sha256-missing",
    "validate_delivery:sha256-upper-case",
    "validate_delivery:sha256-of-other-bytes",
    "validate_delivery:sha256-with-a-prefix",
    "validate_delivery:sha256-truncated",
    "validate_delivery:sha256-a-number",
    "validate_delivery:the-second-member-has-the-bad-digest",
    "validate_delivery:size-is-checked-before-the-digest-but-both-give-one-reason",
    "validate_delivery:a-file-the-manifest-does-not-declare",
    "validate_delivery:an-undeclared-file-after-a-bad-checksum-is-not-reached",
    "validate_delivery:an-undeclared-file-before-the-packet-path-is-checked",
    "validate_delivery:packet-path-missing",
    "validate_delivery:packet-path-empty",
    "validate_delivery:packet-path-hidden",
    "validate_delivery:packet-path-reserved",
    "validate_delivery:packet-path-is-not-a-declared-member",
    "validate_delivery:packet-path-differs-in-case",
    "validate_delivery:packet-path-is-the-manifest",
    "validate_delivery:packet-path-with-a-trailing-slash",
    "validate_delivery:manifest-of-250000-nodes-passes-the-bound",
):
    CASES.retire(vector_id, MOVED)
# The depth bound's text occurred twice in this stem and occurs once in _core_packets, so its guard lost the occurrence number.
for vector_id in (
    "strict_json:depth-lists-65-deep-with-a-leaf",
    "strict_json:depth-lists-66-empty",
    "strict_json:depth-dicts-65-deep-with-a-leaf",
    "strict_json:depth-mixed-65-deep",
    "strict_json:depth-lists-1000-deep",
    "strict_json:depth-lists-2000-deep-empty",
    "validate_delivery:manifest-deep",
):
    CASES.retire(vector_id, MOVED + '; guards were [["depth > MAX_DEPTH", 2]]')
