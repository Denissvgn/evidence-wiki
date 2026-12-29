"""The machine-readable capability contract for this installation.

``evidence-wiki contract`` and ``evidence_wiki.contract()`` answer the same
question -- what does this installation support -- so the payload is built once,
here, below both front ends. The CLI subcommand is now a ``json.dumps`` of this
function's return value; an embedding host calls it in-process instead of
spawning the CLI and parsing its stdout.

The module is private although the function it exports is the public entry point.
A submodule named ``contract`` cannot coexist with a package attribute named
``contract``: the import system binds ``evidence_wiki.contract`` to the *module*
the first time anything imports the submodule -- ``cli`` does, before any caller
reaches the package attribute -- and that binding pre-empts the lazy re-export in
``__init__``, so ``evidence_wiki.contract()`` would raise ``TypeError: 'module'
object is not callable`` depending on import order. Keeping the module private
leaves exactly one meaning for the public name.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import ModuleType
from typing import Any

from . import __version__
from ._core_source import installed_source_digest
from ._onboarding_operations import METHODS as ONBOARDING_METHODS
from ._operations import operation_matrix
from ._script_host import load_packaged_script, shared_assets_root
from .resources import STARTER_DIR, required_asset_manifest

CONTRACT_SCHEMA_VERSION = "1.0"

LIBRARY_API_VERSION = "73"

DOMAIN_PACK_STATE_SCHEMA_VERSION = "1.0"
DOMAIN_PACK_REFRESH_SCHEMA_VERSION = "1.0"
DOMAIN_PACK_LIFECYCLE_COMMANDS = ("pack refresh", "pack adopt")

# Operation names for the embeddable API, written as ``<namespace>.<operation>``:
# ``workspace.*`` are operations on a workspace handle, ``coverage``,
# ``grounding``, ``questions`` and ``normalize`` are the facades reached from a
# handle, ``orchestrate.session.*`` are the operations on the session that
# ``orchestrate.start`` returns, and the unqualified names are module-level
# functions on ``evidence_wiki`` itself.
#
# This list is a *declaration*, deliberately not introspected from live objects.
# Walking ``Workspace`` and its facades at call time would make the published
# contract depend on import order and on whichever half-built namespaces happened
# to be bound when the call landed, and it would silently widen or narrow the
# published API every time an internal helper was renamed. ``library_api.version``
# carries the compatibility signal instead: a host that understands version "1"
# knows exactly which names this list may contain, and a change to the surface
# that version "1" callers cannot absorb bumps the version rather than editing
# the list in place.
LIBRARY_API_SURFACE = (
    "HostRuntime.from_factory",
    "host_qualification",
    "strict_host.qualification",
    "host_backup_recovery.backup",
    "host_backup_recovery.restore",
    "recover_upgrade",
    "protected_head",
    "outcomes.ingest",
    "outcomes.report",
    "research_request",
    "integration_documentation.reference",
    "integration_documentation.render",
    "integration_documentation.agent_input",
    "integration_documentation.proposal",
    "integration_documentation.resolve",
    "integration_documentation.repair",
    "agent_host_context.planner_input",
    "agent_host_context.critic_input",
    "agent_host_context.resolve",
    "workspace.open",
    "workspace.close",
    "workspace.versions",
    "workspace.status",
    "workspace.export_answers",
    "workspace.publish_selected",
    "workspace.doctor",
    "coverage.evaluate",
    "coverage.init",
    "coverage.link",
    "coverage.revision",
    "grounding.verify",
    "normalize.verify",
    "normalize.sources",
    "normalize.profiles",
    "normalize.validate_packet",
    "normalize.validate_execution",
    "normalize.validate_market",
    "sources.inventory",
    "sources.usability",
    "sources.search",
    "sources.build_index",
    "sources.capture_bytes_document",
    "sources.capture_path_document",
    "sources.prepare_capture",
    "sources.capture_revision",
    "sources.resume_capture",
    "source_requests.add",
    "source_requests.list",
    "source_requests.search_proposals",
    "source_requests.fulfill",
    "source_requests.current",
    "source_requests.prepare_acquisition",
    "source_requests.reconcile_acquisition",
    "source_requests.complete_acquisition",
    "source_requests.link_current",
    "source_requests.fulfill_current",
    "research.requirements.current",
    "research.changes",
    "research.impact",
    "research.command",
    "research.command_schemas",
    "research.semantic_schemas",
    "research.session.semantic_report",
    "research.performance_schemas",
    "research.qualify_performance",
    "research.schedule_refresh",
    "research.refresh_schedule_schemas",
    "research.schedule_refresh.current",
    "research.schedule_refresh.poll",
    "research.schedule_refresh.advance",
    "research.refresh",
    "research.refresh_schemas",
    "research.session.refresh",
    "research.history",
    "research.requirements.prepare_revision",
    "research.requirements.revise",
    "strict.check",
    "strict.admit",
    "strict.diagnose",
    "strict.prepare_packet",
    "strict.packet_schemas",
    "strict.prepare_review",
    "strict.register_review",
    "strict.export",
    "strict.service_schemas",
    "strict.repair_schemas",
    "strict.resolution_schemas",
    "strict.brief_schemas",
    "research.session.review_services",
    "research.session.repair_progress",
    "research.session.resolution",
    "research.session.brief",
    "research.session.search_proposals",
    "research.session.prepare_delivery",
    "research.session.deliver",
    "research.session.delivery_status",
    "research.session.reconcile_delivery",
    "strict.review_status",
    "strict.machine_compatibility",
    "strict.supersede_review",
    "strict.revoke_source",
    "mutations.revision",
    "mutations.prepare",
    "mutations.submit",
    "mutations.inspect",
    "mutations.reconcile",
    "research.current",
    "research.next",
    "research.recovery_status",
    "research.reconcile_recovery",
    "research.calculate",
    "research.propose_calculation",
    "research.run_cycle",
    "research.session",
    "research.session.current",
    "research.session.next",
    "research.session.advance",
    "research.session.run_until_terminal",
    "research.session.run_cycle",
    "research.session.acquire",
    "research.session.acquire_evidence",
    "research.session.choose_acquisition",
    "research.session.run_acquisition",
    "research.session.examine_coverage",
    "research.session.examine_counterevidence",
    "research.session.recovery_status",
    "research.session.reconcile_recovery",
    "research.session.calculate",
    "research.session.propose_calculation",
    "research.session.assemble_review_packet",
    "research.session.prepare_acquisition",
    "research.session.host_job",
    "research.session.pending",
    "research.session.reconcile_pending",
    "research.session.cancel_pending",
    "research.session.intake_observation",
    "research.session.report",
    "research.session.close",
    "research.telemetry.record",
    "research.telemetry.report",
    "research.telemetry.project",
    "research.telemetry.deliver",
    "research.telemetry.inspect",
    "research.telemetry.retry",
    "usage.status",
    "usage.transact",
    "usage.check",
    "usage.lineage",
    "usage.materialize",
    "snapshots.prepare",
    "snapshots.export",
    "snapshots.check",
    "temporal.evaluate",
    "assessments.prepare",
    "assessments.issue",
    "assessments.check",
    "assessments.plan_refresh",
    "assessments.apply_refresh",
    "verify_snapshot",
    "verification.quote_match",
    "verification.resolve_location_hint",
    "verification.resolve_pointer",
    "verification.anchor_value_matches",
    "verification.split_record",
    "verification.verify_quote",
    "verification.verify_anchor",
    "verification.validate_normalized_record",
    "questions.claim",
    "questions.release",
    "questions.answer",
    "questions.block",
    "questions.defer",
    "questions.reject",
    "questions.reopen",
    "questions.block_current",
    "questions.reopen_current",
    "questions.approve",
    "questions.review",
    "questions.set_grounding",
    "questions.add_batch",
    "orchestrate.start",
    "orchestrate.session.next",
    "orchestrate.session.submit",
    "orchestrate.session.status",
    "orchestrate.session.retire",
    "orchestrate.session.cleanup_claims",
    "fleet_status",
    "contract",
    *("onboarding." + name for name in ONBOARDING_METHODS),
)


def _normalized_overlay_sha256(overlay_path: Path, yaml_module: ModuleType) -> str:
    """Hash an overlay's data model rather than its presentation.

    Comments, key order, and quoting do not identify a pack revision. Refresh
    therefore uses the same canonical JSON material for its overlay identity so
    a presentation-only edit does not make a workspace appear out of date.
    """
    document = yaml_module.safe_load(overlay_path.read_text(encoding="utf-8"))
    canonical = json.dumps(
        document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _domain_pack_tree_sha256(pack_root: Path) -> str:
    """Return the content identity of every regular, non-symlink pack file."""
    digest = hashlib.sha256()
    paths = sorted(
        (
            path
            for path in pack_root.rglob("*")
            if path.is_file() and not path.is_symlink()
        ),
        key=lambda path: path.relative_to(pack_root).as_posix(),
    )
    for path in paths:
        relative = path.relative_to(pack_root).as_posix()
        file_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{relative}\0{file_sha256}\n".encode())
    return digest.hexdigest()


def _bundled_domain_pack_metadata(root: Path, yaml_module: ModuleType) -> dict[str, dict[str, str]]:
    """Describe the revisions bundled with this installation.

    The installed pack inventory used by policy discovery is deliberately left
    unchanged. This is a separate lifecycle-oriented view whose digest fields
    let tooling compare content without treating the display version as an
    ordered upgrade number.
    """
    domain_packs_root = root / "domain-packs"
    result: dict[str, dict[str, str]] = {}
    if not domain_packs_root.is_dir():
        return result
    for overlay_path in sorted(domain_packs_root.glob("*/research.overlay.yml")):
        try:
            document = yaml_module.safe_load(overlay_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml_module.YAMLError):
            continue
        if not isinstance(document, dict):
            continue
        domain_pack = document.get("domain_pack")
        if not isinstance(domain_pack, dict):
            continue
        name = domain_pack.get("name")
        version = domain_pack.get("version")
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(version, str)
            or not version.strip()
        ):
            continue
        try:
            overlay_sha256 = _normalized_overlay_sha256(overlay_path, yaml_module)
            tree_sha256 = _domain_pack_tree_sha256(overlay_path.parent)
        except (OSError, TypeError, ValueError):
            continue
        result[name.strip()] = {
            "version": version.strip(),
            "overlay_sha256": overlay_sha256,
            "tree_sha256": tree_sha256,
        }
    return result


def _pack_policy_vocabularies(root: Path, coverage_module: ModuleType, yaml_module: ModuleType) -> dict[str, dict[str, dict[str, str]]]:
    domain_packs_root = root / "domain-packs"
    result: dict[str, dict[str, dict[str, str]]] = {}
    if not domain_packs_root.is_dir():
        return result
    for overlay_path in sorted(domain_packs_root.glob("*/research.overlay.yml")):
        try:
            document = yaml_module.safe_load(overlay_path.read_text(encoding="utf-8")) or {}
        except OSError:
            continue
        except yaml_module.YAMLError:
            continue
        if not isinstance(document, dict):
            continue
        domain_pack = document.get("domain_pack")
        if not isinstance(domain_pack, dict):
            continue
        name = domain_pack.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            vocabularies = coverage_module.domain_pack_policy_vocabularies({"domain_pack": domain_pack})
        except coverage_module.CoverageManifestError:
            continue
        if any(vocabularies.values()):
            result[name.strip()] = vocabularies
    return result


def _pack_policy_rules(
    root: Path, policy_primitives_module: ModuleType, yaml_module: ModuleType
) -> dict[str, dict[str, dict[str, Any]]]:
    """Walk installed domain packs for deterministic ``policy_rules`` declarations.

    Deliberately mirrors :func:`_pack_policy_vocabularies`: the same directory walk
    and the same per-pack failure posture -- missing directory, ``OSError``,
    ``YAMLError``, a non-dict document or ``domain_pack``, a blank name, and the
    primitives module's own :class:`PolicyRuleError` all ``continue`` rather than
    raise, so one broken pack never takes ``evidence-wiki contract`` down with it.
    No coverage module is needed here: ``pack_policy_rules`` already cross-checks a
    declared rule against the pack's own ``policy_vocabularies``, since both
    sections live in the single ``domain_pack`` mapping this walk reads once.
    """
    domain_packs_root = root / "domain-packs"
    result: dict[str, dict[str, dict[str, Any]]] = {}
    if not domain_packs_root.is_dir():
        return result
    for overlay_path in sorted(domain_packs_root.glob("*/research.overlay.yml")):
        try:
            document = yaml_module.safe_load(overlay_path.read_text(encoding="utf-8")) or {}
        except OSError:
            continue
        except yaml_module.YAMLError:
            continue
        if not isinstance(document, dict):
            continue
        domain_pack = document.get("domain_pack")
        if not isinstance(domain_pack, dict):
            continue
        name = domain_pack.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        try:
            rules = policy_primitives_module.pack_policy_rules({"domain_pack": domain_pack})
        except policy_primitives_module.PolicyRuleError:
            continue
        if not rules:
            continue
        # Summarized by the primitives module itself, so `evidence-wiki contract` and
        # `evidence-wiki pack validate` cannot drift into reporting the same pack
        # differently.
        result[name.strip()] = {
            policy_id: policy_primitives_module.rule_summary(rule) for policy_id, rule in rules.items()
        }
    return result


def contract() -> dict:
    """Return this installation's capability contract as a plain dict.

    The value is freshly built and caller-owned on every call: an in-process
    consumer that mutates it -- the published JSON Schema documents especially --
    must not be able to alter what the next caller sees.
    """
    import yaml

    from . import orchestration
    from .agent_execution import PROFILE_SCHEMA_VERSIONS
    from .artifact_delivery_contracts import schemas as delivery_schemas
    from .environment import SERVICE_VARIABLES
    from .extension_contracts import index as extension_index
    from .host_qualification_contracts import schemas as host_qualification_schemas
    from .mutation_contracts import MAX_BYTES as MUTATION_MAX_BYTES
    from .mutation_contracts import OPERATIONS as MUTATION_OPERATIONS
    from .mutation_contracts import schemas as mutation_schemas
    from .mutation_store import MAX_RECORD_BYTES, MAX_STAGE_BLOB_BYTES, MAX_STAGE_BLOBS, MAX_STAGE_BYTES
    from .onboarding_schemas import contract_index
    from .orchestration_schemas import public_orchestration_schema_documents
    from .pack_authoring_contracts import contract_index as pack_authoring_index
    from .pack_commands import contract_index as pack_contract_index
    from .pack_revision_contracts import contract_index as pack_revision_index
    from .planning_contracts import contract_index as planning_contract_index
    from .research_contracts import contract_index as research_contract_index
    from .setup_contracts import contract_index as setup_contract_index
    from .source_contracts import contract_index as source_contract_index

    # ``shared_assets_root()``, not a private ``with assets_root()`` block. A
    # library caller polls the contract or rebuilds it per workspace handle, and
    # on a zip install every separate entry re-extracts the whole asset tree and
    # seeds a disjoint script-module cache, since that cache is keyed by the
    # resolved script directory. Entering once per process bounds both. The
    # per-command ``with assets_root()`` entry survives only in the subcommands
    # that were never routed through the library API -- ``init``/``deploy``,
    # ``upgrade``, ``pack validate``, ``serve-mcp`` and ``orchestrator-guide``;
    # the ``contract`` subcommand is a one-shot process, so releasing this root at
    # interpreter exit is indistinguishable from releasing it at block exit, and
    # no path from the root reaches the payload, so stdout is unchanged either way.
    root = shared_assets_root()
    starter_root = root / STARTER_DIR
    metadata = yaml.safe_load((starter_root / "workspace-system.yml").read_text(encoding="utf-8")) or {}
    workspace_system = metadata.get("workspace_system") if isinstance(metadata, dict) else {}
    if not isinstance(workspace_system, dict):
        workspace_system = {}
    initializer = load_packaged_script(root, "init_research_workspace")
    strict_contract = load_packaged_script(root, "_strict_contract")
    revision_module = load_packaged_script(root, "_evidence_revision")
    computation_contract = load_packaged_script(root, "_computation_contract")
    status_module = load_packaged_script(root, "workspace_status")
    intake_module = load_packaged_script(root, "intake_questions")
    export_module = load_packaged_script(root, "export_answers")
    source_requests_module = load_packaged_script(root, "source_requests")
    fetch_sources_module = load_packaged_script(root, "fetch_sources")
    verify_citations_module = load_packaged_script(root, "verify_citations")
    verify_quotes_module = load_packaged_script(root, "verify_quotes")
    discover_sources_module = load_packaged_script(root, "discover_sources")
    normalized_contract_module = load_packaged_script(root, "_normalized_contract")
    normalize_sources_module = load_packaged_script(root, "normalize_sources")
    qualified_packet_module = load_packaged_script(root, "qualified_packet")
    mcp_module = load_packaged_script(root, "serve_mcp")
    script_errors_module = load_packaged_script(root, "_script_errors")
    provider_registry_module = load_packaged_script(root, "_provider_registry")
    question_claim_module = load_packaged_script(root, "question_claim")
    question_resolve_module = load_packaged_script(root, "question_resolve")
    run_report_module = load_packaged_script(root, "run_report")
    coverage_manifest_module = load_packaged_script(root, "coverage_manifest")
    publication_readiness_module = load_packaged_script(root, "publication_readiness")
    fleet_status_module = load_packaged_script(root, "fleet_status")
    policy_primitives_module = load_packaged_script(root, "_policy_primitives")
    base_policy_definitions = coverage_manifest_module.base_policy_vocabularies()
    installed_pack_policy_definitions = _pack_policy_vocabularies(root, coverage_manifest_module, yaml)
    installed_pack_policy_rules = _pack_policy_rules(root, policy_primitives_module, yaml)
    bundled_pack_metadata = _bundled_domain_pack_metadata(root, yaml)
    merged_policy_definitions = coverage_manifest_module.base_policy_vocabularies()
    for pack_vocabularies in installed_pack_policy_definitions.values():
        for field, definitions in pack_vocabularies.items():
            merged_policy_definitions.setdefault(field, {}).update(definitions)
    policy_vocabularies = {
        field: sorted(definitions)
        for field, definitions in merged_policy_definitions.items()
    }
    policy_vocabularies["artifact_kinds"] = sorted(coverage_manifest_module.ALLOWED_ARTIFACT_KINDS)
    return {
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "package": "evidence-wiki",
        "package_version": __version__,
        "starter_version": workspace_system.get("starter_version"),
        "starter_schema_version": workspace_system.get("schema_version"),
        "compatible_research_yml_contract": workspace_system.get("compatible_research_yml_contract"),
        "profile_schema_versions": [initializer.PROFILE_SCHEMA_VERSION],
        "environment_setup": {
            "commands": ["env check", "env run"],
            "report_schema": "evidence-environment/v1",
            "services": dict(SERVICE_VARIABLES),
            "additional_variables": "--require-env NAME",
            "validation": "presence_only",
            "prompt": "explicit_terminal_only",
            "credential_scope": "selected_command_and_children",
            "credentials_persisted": False,
            "guide": "docs/environment-setup.md",
        },
        "onboarding_contract": contract_index(),
        "pack_discovery": pack_contract_index(),
        "pack_authoring": pack_authoring_index(),
        "pack_revisions": pack_revision_index(),
        "onboarding_extensions": extension_index(),
        "source_usability": source_contract_index(),
        "research_planning": planning_contract_index(),
        "installed_agent": {
            "capability": "installed-agent/v1", "bootstrap_command": "evidence-wiki agent --format json",
            "summary_command": "evidence-wiki agent summary --format json",
            "resource_index_command": "evidence-wiki agent resources --format json",
            "resource_command": "evidence-wiki agent resource ID --format json",
            "resource_accessor": "evidence_wiki.agent_resources.resource_document",
            "bootstrap_schema": "onboarding/bootstrap/v3", "resource_schema": "onboarding/resource/v2",
            "summary_schema": "onboarding/capabilities/v2", "guide": "guide/bootstrap/v1",
            "resource_pages": "up to 128 entries; explicit total, returned and truncation bounds; offset/limit on resource index",
            "maximum_summary_bytes": 32768, "workspace_required": False,
            "framework_matrix": "framework/compatibility/v1", "portable_bundle": "framework/bundle/v1",
            "tool_schemas": ["evidence-framework-call/v1", "evidence-framework-call/v2", "evidence-framework-result/v1"],
            "pi_bridge": {"api": "evidence_wiki.pi_bridge.PiRpcBridge", "managed_runner": False,
                          "host_enforced": False, "automatic_replay": False},
        },
        "host_qualification": {"method": "host_qualification", "schema": "research-host-qualification/v1",
            "selective_schema": "research-host-qualification/v2",
            "schema_selection": "v2 when retained authenticated applications include a selective review; otherwise v1",
            "schema_documents": host_qualification_schemas(),
            "scope": "current configured native credentials and retained authenticated attempts, contexts and review attestations",
            "host_enforced": "semantic boundary unsupported; separate measured SBPL draft-only observation",
            "protected_host_method": "strict_host.qualification", "protected_host_schema": "research-protected-host-qualification/v1",
            "limits": {"attempts": 64, "report_bytes": 262144}, "provider_execution": "not_probed"},
        "review_services": {"status_schema": "research-review-service-status/v1", "plan_schema": "research-review-service-plan/v1",
            "policy": "research-run-policy/v3 or v4 explicit approved alternatives", "profile": "research-execution-profile/v8",
            "credentials": "provisioned parent key/native role usability only; no enrollment, discovery or service-health assertion",
            "execution": "retained owned execution and current actual-target qualification are separate",
            "budget": "shared immutable role-slot ceiling; unknown occupied work and semantic failure never fail over",
            "unsupported_combinations": ["alternate service routes with DisagreementPlan in profile v8"],
            "scoped_repair_profile": "research-execution-profile/v9 with exact ServiceRepairBinding"},
        "scoped_repair": {"progress_schema": "research-repair-progress/v1", "diff_schema": "research-repair-diff/v1",
            "binding_schema": "research-service-repair-binding/v1", "progress": "current permitted-only history projection; not approval",
            "protected_handoff": "research-execution-profile/v10 NativeInputHandoff; exact bundled subprocess only; held native usage through bounded stdin delivery",
            "handoff_schema": "research-native-input-handoff/v1",
            "materials": "native strict v1/v2 claims, scientific calculation values/units/time/invariants and exact source dependencies",
            "first_passes": "logical slot plus actual current qualified controller/configuration and native review",
            "limits": "existing run journal and frozen repair/role budgets; unchanged or exhausted repairs remain unresolved"},
        "research_resolution": {"schema": "research-question-resolution/v1",
            "dependency_schema": "research-question-resolution/v2",
            "method": "research.session.resolution", "schemas": "strict.resolution_schemas",
            "grants": ["research_session.resolution", "resolution_operations.current"],
            "selection": "every frozen original and its native derived questions; no caller approval dictionaries",
            "eligibility": "current native publication, complete mandatory actual-target reviews in the authenticated session and exact frozen policy",
            "partial": "per-original derived subset only under frozen allow_partial; original accepted counts unchanged",
            "basis": "permitted-content domain commitment or null; v2 retains public native claim provenance; raw material and review attestations remain private",
            "effects": "read-only; lifecycle and external-action authority are separate",
            "limits": {"originals": 100, "questions": 300, "bytes": 1048576}},
        "research_brief": {"schemas": ["research-current-brief/v1", "research-brief-markdown/v1"],
            "method": "research.session.brief", "schema_method": "strict.brief_schemas",
            "formats": ["structured", "markdown"], "maximum_bytes": 1048576,
            "source": "installed current resolution under native private closing custody",
            "effects": "read-only; no implicit critic dispatch or external action",
            "rendering": "fixed literal projection; no recommendation or substantive edit",
            "readability": {"profile": "research-execution-profile/v11", "purpose": "readability",
                "schemas": ["research-readability-input/v1", "research-readability-issues/v1", "research-readability-plan/v1", "research-readability-input-handoff/v1"],
                "qualification": "distinct protected finite scalar preservation; not general language or semantic truth",
                "input": "complete blind permitted inventory and shared fixed presentation; parent keys and prior verdict details withheld",
                "output": "bounded enum existing-field pointers and exact hashes; no prose edits or approval",
                "effects": "explicit configured preterminal execution; material issues require scoped repair and fresh ordinary reviews",
                "custody": "exact bundled non-repair stdin lease; unknown effects retained for reconciliation"}},
        "research_artifact_delivery": {
            "schemas": sorted(delivery_schemas()), "schema_documents": delivery_schemas(),
            "profile": "research-execution-profile/v12",
            "methods": ["research.session.prepare_delivery", "research.session.deliver",
                "research.session.delivery_status", "research.session.reconcile_delivery"],
            "adapter": "native_posix_run_file", "replacement": "never",
            "selection": "frozen ArtifactDeliveryPlan and opaque ArtifactDestination references",
            "gate": "fresh current native brief and source closure before the protected completion receipt",
            "boundary": "artifact_checked; host_enforced not qualified by this adapter",
            "release": "one scoped measured Release proposal; no semantic qualification claimed",
            "reconciliation": "protected completed owner receipt only; no redispatch, deadline renewal or terminal reopening",
            "unknown": "a linked file without completed owner checks remains uncertain",
            "limits": {"artifact_bytes": 1048576, "destinations": 16, "live_writers": 16},
            "remote_delivery": "unsupported"},
        "research_commands": {
            "request_schema": "research-command-request/v1", "result_schema": "research-command-result/v1",
            "method": "research.command", "runtime": "explicit owner-private file, HostRuntime.from_services or bounded HostRuntime.from_factory",
            "noninteractive": "no user stdin reads, prompts, implicit credentials, daemon or plugin discovery",
            "scope": "run-cycle/refresh and bounded current/brief/resolution/recovery/history/impact/changes reads",
            "errors": "exact public typed envelope and exit status; capability refusal is terminal transport data, not a completed research run"},
        "research_semantic_judging": {
            "profile": "research-execution-profile/v13", "selection": "explicit SemanticJudgingPlan with protected recalibration",
            "schema_method": "research.semantic_schemas", "report_method": "research.session.semantic_report",
            "roles": ["evidence", "scope_units", "counterevidence", "adjudicator"],
            "dimensions": ["support", "scoped_correctness", "missing_material_evidence", "appropriate_abstention", "unnecessary_refusal"],
            "context": "exact original and required units, candidate peers and all current authorized sources; fresh blind aliases and ordering",
            "adjudication": "existing finite investigation allowance; advisory findings add no native approval vote",
            "references": "independently reproduced finite declarations kept separate from agent-adjudicated findings; published provenance needs its owner",
            "scope": "finite structured observation only; unsupported/refusal-only contexts remain unknown",
            "accuracy": "no definitive general accuracy or per-dimension calibration claim",
            "effects": "opt-in native execution uses original journals, grants and budgets; report is read-only"},
        "scoped_research_transport": {
            "capability": "scoped-research-tools/v1", "server": "serve-onboarding-mcp",
            "method": "research.command", "runtime_selection": "startup only; HostRuntime services, private file or explicit private factory with one allowed root",
            "grants": "startup-selected operation set intersected with native host/root/policy permissions",
            "recovery": "retained request IDs, native pending/cancel/reconcile and current original budgets",
            "cancellation": "safe host OperationControl checkpoints; no rollback or approval reuse",
            "client_requests": "no sampling, elicitation or interactive authorization",
            "legacy": "serve-mcp remains a separate workspace protocol"},
        "research_performance": {
            "schema": "research-performance-qualification/v1", "method": "research.qualify_performance",
            "scope": "synthetic native strict/assessment/packet/output codec bounds; not publication or evidence acceptance",
            "agents": "configured integration workload selector and independent evaluator accounting critic",
            "measurement": "fresh interpreter first call, warm and repeated updated fixtures; serialization, tracemalloc and RSS",
            "gate": "fixed thresholds and complete authenticated accounting; unknown/truncated cannot qualify",
            "limits": {"workloads": 12, "samples_per_workload": 4, "model_attempts": 2, "bytes": 1048576}},
        "research_refresh_schedule": {
            "schema": "research-refresh-schedule-status/v1", "factory": "research.schedule_refresh",
            "daemon": "none; explicit external host poll/advance only",
            "policy": "stored immutable RunPolicy, profile, authority and owner generation",
            "notices": "inert hints; deduplicated IDs, per-source sequence ordering, current source permissions",
            "reconciliation": "same native refresh identity only; unknown dispatch never starts another run",
            "limits": {"runs": 8, "notices": 64, "commands": 128, "events": 256, "page": 32}},
        "research_refresh": {
            "schema": "research-refresh-result/v1", "method": "research.refresh",
            "session_method": "research.session.refresh", "planner": "scoped planner selects exact native refresh preparation",
            "lifecycle": "new run linked to an authenticated terminal parent; terminal history remains immutable",
            "invalidation": "unique native material marker; fresh draft and mandatory review for every original",
            "budgets": "explicit new-run allocation; prior unknown external accounting blocks refresh",
            "source_updates": "at most sixteen frozen acquisitions through the existing transport/capture/normalization/fulfillment owners",
            "historical": "previous recording and material reuse establish no current approval",
            "limits": {"steps": 64, "result_bytes": 1048576}},
        "research_impact": {
            "schema": "research-current-impact/v1", "method": "research.impact",
            "grant": "impact_operations.current", "comparison_grant": "change_operations.current",
            "basis": "native current whole-workspace strict evaluation; declared dependency edges cannot narrow approval reuse",
            "dependencies": "sources, transitive premises, calculations, questions, policy, permission, implementation and time",
            "legacy_assessments": "separate refresh contract; never strict approval",
            "limits": {"claims": 100, "bytes": 1048576}, "effects": "read_only_no_remote_refresh"},
        "research_history": {
            "schema": "research-decision-history/v1", "method": "research.history",
            "kinds": ["claim", "source", "review", "brief"],
            "authentication": "original host observer authenticates retained native binding and journal",
            "authority": "current host roots, protected original source scope and current retained revision rights",
            "qualification": "historical host records establish no current eligibility or semantic truth",
            "limits": {"records_per_page": 32, "source_bytes": 65536, "result_bytes": 1048576},
            "effects": "read-only; no run, provider, review, delivery, deletion or restoration",
            "retention": "host-managed native journal and protected source/delivery stores",
            "continuation": "next_index and required expected_history_basis_id pin an opaque authenticated journal basis; pages never establish acceptance"},
        "strict_evidence": {
            "capability": "strict-evidence/v1",
            "schemas": sorted(strict_contract.schema_documents()),
            "schema_command": "evidence-wiki strict schemas --schema-id ID",
            "commands": ["strict check", "strict prepare-review", "strict review", "strict export"],
            "default_new_request": "onboarding/research_request/v2",
            "assurance_modes": ["artifact_checked", "host_enforced"],
            "host_api": "evidence_wiki.strict_host.StrictResearchHost",
            "host_operations": ["draft", "answer", "release"],
            "parent_work_orders": {"supported": False, "reason": "protected_parent_intake_unavailable"},
            "worker_processes": "single process; spawning and detached children denied",
            "host_backend": {"id": "darwin-sbpl", "availability": "requires successful live probe"},
            "review_authority": "existing external host trust policy and evidence event store; POSIX storage",
            "review_status": "latest matching current basis; later fail supersedes prior pass",
            "review_basis_modes": {"evidence-strict-policy/v1": "whole_workspace",
                "evidence-strict-policy/v2": "claim_dependencies_v1 with protected dependency delivery and original custody"},
            "machine_preflight": "current strict and coverage owner before new machine work; incompatible finite stop",
            "revocation_routes": {"source_revision": "strict.revoke_source via signed usage transaction",
                "keys_envelopes": "external host authority policy owner; no SDK policy writer",
                "supersession": "strict.supersede_review via newer signed current-basis registration"},
            "review_actions": ["register-strict-review", "register-strict-human-review"],
            "unsupported_checks": ["automatic_semantic_truth_verification"],
            "limits": {"artifact_bytes": strict_contract.MAX_BYTES, "claims": strict_contract.MAX_CLAIMS,
                       "questions": 100, "evidence_per_claim": 16, "worker_seconds": 600},
            "contract_document": "docs/strict-evidence.md",
        },
        "computation": {
            "capability": "declarative-computation/v1",
            "schemas": sorted(computation_contract.schemas()),
            "schema_accessor": "evidence_wiki.computation.schema_document",
            "python_api": "evidence_wiki.computation.execute",
            "read_operations": ["schemas", "check", "aggregate", "evaluate", "verify", "schedule"],
            "write_operations": ["write", "apply-warnings", "dispatch"],
            "script_entrypoints": ["aggregate_records.py", "evaluate_formulas.py", "verify_assertions.py", "schedule_milestones.py"],
            "execution_owner": "shared packaged or copied workspace helpers",
            "mutation_preconditions": ["explicit invocation", "current result identity", "idempotent request identity", "supported workspace lock"],
            "platform_requirements": "descriptor-relative no-follow workspace capture and publication; unavailable primitives refuse",
            "numeric_wire": "finite decimal strings; bounded control integers",
            "expression_functions": sorted(computation_contract.FUNCTIONS),
            "strict_claim_schema": "evidence-strict-claims/v2",
            "error_codes": {"COMPUTATION_REFUSED": {"exit_code": 2}, "COMPUTATION_BUSY": {"exit_code": 6}},
            "invariant_failure_exit_code": 3,
            "limits": {"artifact_bytes": computation_contract.MAX_BYTES, "records": computation_contract.MAX_RECORDS,
                       "sources": computation_contract.MAX_SOURCES, "groups": computation_contract.MAX_GROUPS},
            "contract_document": "docs/declarative-computation.md",
            "example_candidates": sorted(path.relative_to(starter_root).as_posix()
                                         for path in (starter_root / "docs/computation-examples").glob("*") if path.is_dir()),
        },
        "workspace_application": setup_contract_index(),
        "caller_research": research_contract_index(),
        "serialized_mutations": {
            "operations": list(MUTATION_OPERATIONS),
            "schema_documents": mutation_schemas(),
            "limits": {
                "request_bytes": MUTATION_MAX_BYTES,
                "workspace_files": revision_module.MAX_FILES,
                "workspace_entries": revision_module.MAX_ENTRIES,
                "workspace_bytes": revision_module.MAX_BYTES,
                "workspace_file_bytes": revision_module.MAX_FILE_BYTES,
                "workspace_depth": revision_module.MAX_DEPTH,
                "capture_attempts": 1,
                "checkpoint_bytes": MAX_RECORD_BYTES,
                "staged_artifact_slots": MAX_STAGE_BLOBS,
                "staged_artifact_bytes": MAX_STAGE_BLOB_BYTES,
                "staged_request_bytes": MAX_STAGE_BYTES,
            },
            "control_selection": "HostContext.mutation_control_directory",
            "serialization_scope": "same workspace and same host-selected control directory",
            "replay": "immutable historical outcome; no current authorization or acceptance",
            "recovery": "inspect canonical effects; unknown partial effects never blindly redispatch",
        },
        "draft_admission": {
            "proposal_schema": "evidence-draft-proposal/v1",
            "owner": "configured strict claims inventory",
            "acceptance": "unaccepted draft; no review or question status effects",
            "original_source_scope": "frozen native absolute files/directories inside the original workspace; URI, relative and external extents unsupported",
            "publication_eligibility": "current source age and usage permission rechecked before new publication",
            "report_clock": "admitted_at is the retained plan validation clock; actual completion timing is not reconstructed",
            "computation": "strict v2 calculation references reproduced by the current deterministic native owner",
            "multi_origin_question_mapping": "unsupported; explicit refusal",
        },
        "research_sessions": {
            "schemas": ["research-session-current/v1", "research-session-next/v1",
                        "research-session-binding/v1", "research-session-step/v1",
                        "research-session-current/v2", "research-session-next/v2",
                        "research-session-binding/v2", "research-session-step/v2", "research-session-next/v3", "research-session-next/v4"],
            "schema_accessor": "evidence_wiki.research_session_contracts.schema_document",
            "work_cycle_result": "research-work-cycle-result/v1",
            "work_cycle_result_schema_accessor": "evidence_wiki.cycle_result_contracts.schema_document",
            "work_cycle": "one immutable host request composed over existing native run/effect owners; finite drive exhaustion closes canonically while unresolved external reservations remain unknown",
            "state_owner": "canonical run state and event journal",
            "advice": "inert current accounting and bounded next-work descriptions",
            "advance_profile": "legacy finite refusal; explicit ResearchExecution enables bounded canonical generation, admission, independent review and release",
            "host_jobs": "immutable generation/evaluation attempts; one active external reservation; settled attempts permit subsequent work",
            "pending_schema": "research-pending-work/v1",
            "pending_schema_accessor": "evidence_wiki.pending_work_contracts.schema_document",
            "pending_profile": "legacy unknown fallback; explicit host execution distinguishes requested cancellation, authenticated stop and historical completion",
            "reservation": "serialized under native workspace and canonical run gates; unknown usage retains the reservation",
            "deadline": "job lease capped by the original canonical run deadline; calls do not reset the allowance",
            "model_executor": "host_selected",
            "execution_profile": "ExecutionProfile and ResearchExecution; no mandatory model SDK",
            "execution_profile_schemas": list(PROFILE_SCHEMA_VERSIONS),
            "scheduling": "optional frozen role/controller aggregate caps, configured worker failover and bounded authenticated retry/backoff",
            "offline_executor": "DeterministicOfflineExecutor; measured local work, zero provider use, fixtures cannot qualify semantic review",
            "role_isolation": "optional frozen role scopes and exact configured controllers; fresh blinded parent-bound review contexts; independent control/context/model dimensions remain separate",
            "review_context": "research-review-context/v1, v2, v5 and explicitly selected v3 or v4; v2 retains calculation inputs; v5 is v1 or v2 with every source body in content_parts, for sources over 65,536 characters; v3 binds complete closure separately from the legacy strict snapshot; v4 carries dependency material with original private custody; missing or truncated decisive evidence is incomplete",
            "execution_observation": "research-execution-observation/v1",
            "execution_report": "research-execution-report/v2",
            "execution_report_schema_accessor": "evidence_wiki.execution_reporting.schema_document",
            "acquisition": "approved normalized native evidence; scoped preparation only where canonical owners support the selected host; protected pending capture requires host sanitization; external acquisition unsupported",
            "source_scope": "v1 exact identities; policy v2 permits frozen native extents with owner-derived complete source bindings",
            "calibration": "optional profile v4 with protected finite executable references, independent material counts, abstention and five sensitivity axes; exact current domain/settings/host withdrawal probes; no legacy qualification promotion",
            "calibration_domain": "finite-structured-observation; unrestricted prose and unsupported data remain qualification_unknown",
            "disagreement": "optional DisagreementPlan profile v5; independent Evidence and Critic first passes, at most two targeted repairs and one qualified auxiliary investigation per claim, subordinate to frozen run allowances; no adjudicator approval or native failure override",
            "qualification": "host-authenticated protected references tied to exact policy, model, prompt, controller, rubric, domain and expiry; host must withdraw frozen services when qualification is revoked",
            "operational_limits": "configured host required; reference subprocess bounds do not establish malicious-worker isolation or general semantic quality",
            "acceptance": "current canonical release is separate from workflow qualification",
        },
        "coverage_examination": {
            "schemas": ["evidence-coverage-instruction/v1", "evidence-coverage-proposal/v1", "evidence-counterevidence-proposal/v1"],
            "roles": "explicit coverage worker and independent scoped critic; measured non-offline host output required",
            "effects": "canonical coverage links/evaluation only; counter findings retain actual bounded retrieval observations",
            "release": "current qualified independent findings and producer provenance; material objections block; bounded absence remains unknown",
            "next_schema": "research-session-next/v3 for examination work; existing next/v2 retains its operation enum",
            "acceptance": "no semantic approval or rights conferred by proposal, anchor match, query result or coverage link",
        },
        "research_recovery": {
            "schema": "research-recovery-status/v1",
            "schema_accessor": "evidence_wiki.recovery_contracts.schema_document",
            "owner": "existing authenticated native run journal, original immutable host/policy/execution binding and current question holders",
            "status": "read-only bounded effect inventory and current next work; terminal observation cannot reopen a run",
            "reconcile": "observe exact retained receipts or question postconditions; no model/fetch redispatch, lease renewal or foreign ownership transfer",
            "unknown": "unobserved external effects remain occupied; history_unknown may later acquire an exact owner receipt",
        },
        "calculation_interpretation": {
            "schemas": ["evidence-calculation-proposal/v1", "evidence-calculation-selection/v1", "research-calculation-context/v1"],
            "schema_accessor": "evidence_wiki.calculation_contracts.schema_document",
            "execution_profile": "research-execution-profile/v6 only for scoped calculation; prior profile documents unchanged",
            "job_schema": "research-host-job/v4",
            "review_context": "research-review-context/v2",
            "owner": "shared deterministic computation engine; native values, inputs, definitions, rounding, units and invariants remain authoritative",
            "roles": "explicit scoped Calculation proposer and separately configured native evaluator",
            "acceptance": "formula selection and agent agreement supply no semantic approval; strict v2 requires current owner results and authenticated independent reviews",
        },
        "machine_review_delivery": {
            "schema_accessor": "evidence_wiki.review_packet_contracts.schema_document",
            "profile": "research-execution-profile/v7 with legacy ReviewDelivery, v14 with complete context, or v15 with dependency context, or v16/v17 with an explicit bounded review application lease; older documents unchanged",
            "packet": "complete blinded sources, native computations when configured, mechanical diagnostics and current bounded counter context",
            "scope": "protected native owner revalidation per page, before dispatch, signing and application",
            "delivery": "bounded host-assembled input and authenticated attempt digest; header alone is a planned descriptor",
            "unknown": "missing, truncated, stale, withdrawn or oversized decisive context cannot authorize review application",
            "semantics": "delivery proves provided bytes only; worker comprehension and genuine model quality remain unobserved",
        },
        "review_application_lease": {
            "profile": "research-execution-profile/v16 with lease/v1 or v17 with explicit lease/v2 ReviewApplicationLease",
            "job_schema": "research-host-job/v5 for lease/v1 or v6 for lease/v2",
            "window": "review_application_window(session) freezes one original host service start and absolute end before assembly",
            "bounds": "lease/v1 at most 1800 seconds; explicit lease/v2 at most 3600 seconds, within original run and host-selected authority expiry; native worker timeout and deadline remain at most 600 seconds",
            "eligibility": "ordinary scoped contextual evaluate only; timely successful worker receipt and all current authority, source, qualification and basis checks remain required",
            "recovery": "stored attempt lease only; no renewal or expired legacy attempt promotion",
        },
        "claim_diagnostics": {
            "schema": "evidence-claim-diagnostics/v1",
            "schema_accessor": "evidence_wiki.claim_diagnostics.schema_document",
            "profile": "read-only per-claim mechanical native source/anchor/revision/usage diagnostics; semantic approval and acceptance remain unevaluated",
            "basis": "caller proposal and permitted mechanical/usage facts; full workspace closing revision stays private",
        },
        "acquisition": {
            "schemas": ["evidence-acquisition-instruction/v1", "evidence-acquisition-agent-workflow-result/v1", "evidence-acquisition-agent-result/v1", "evidence-acquisition-workflow-result/v1", "evidence-acquisition-transport-result/v1", "evidence-acquisition-preparation/v1",
                "evidence-acquisition-reconciliation/v1", "evidence-acquisition-fulfillment/v1"],
            "schema_accessor": "evidence_wiki.acquisition_contracts.schema_document",
            "receipt_owner": "existing private mutation capture and strict fulfillment intents",
            "scope": "current frozen request/material/usage before fulfillment; historical receipts do not prove current usability",
            "authority": "inert proposals and observations; native permission and budget owners remain required",
            "transport": "explicit bound session native web GET; frozen original scope/aggregate byte/download reservation before transport; no implicit refetch of unobserved effects",
        },
        "research_setup": {
            "entry": "Onboarding.prepare, check_plan, apply, setup_status",
            "schemas": ["research-setup-preparation/v1", "research-setup-status/v1"],
            "schema_accessor": "evidence_wiki.setup_contracts.schema_document",
            "recovery": "exact stored plan/request/ownership; checks rerun through apply",
            "status": "read-only existing journal and current artifact capture; archived readiness is not a current check",
            "worker": "fixed bounded installed owners; selected contexts exclude ambient authority/state/provider credentials",
            "protected_worker": "unsupported; selected protected state/authority/control or trust configuration refuses before effects",
            "acceptance": "setup ready, native research scope compatibility and accepted evidence remain separate",
        },
        "telemetry": {
            "schema_accessor": "evidence_wiki.telemetry_contracts.schema_document",
            "state_owner": "canonical run journal; private delivery operation metadata",
            "measurement_verifier": "optional explicit host callback; producer references do not authenticate",
            "whole_execution_coverage": "execution-session reports attest predeclared session-work scope; wider host/human coverage remains unknown unless independently observed",
            "execution_report": "research-execution-report/v2 via report(execution_session=...) or session.report()",
            "projection": "redacted declared report; measurement authentication is not reverified",
            "delivery": "explicit host-selected deadline sink; core cannot interrupt arbitrary Python callback",
            "replay": "exact logical event identity and immutable attempts; uncertain delivery never blindly retries",
        },
        "outcome_observations": {
            "entry": "OutcomeIngestion with host-selected ObservationSource and ObservationVerifier",
            "schema_accessor": "evidence_wiki.outcome_contracts.schema_document",
            "schemas": ["outcome-observation-batch/v1", "outcome-observation-verification/v1",
                        "outcome-observation-retained/v1", "outcome-observation-report/v1"],
            "grants": ["outcomes.ingest", "outcomes.report"],
            "verification": "original producer/class and full batch/receipt binding; fresh import and report closing checks",
            "evidence_classes": ["deterministic_verified", "agent_adjudicated", "simulated", "externally_observed"],
            "state_owner": "application-selected retention; no research or policy mutation",
            "unknowns": "absent external inputs yield adoption_unobserved and business_value_unobserved",
            "qualification": "optional measurements never gate unrelated technical checks or grant native research acceptance",
        },
        "upgrade_compatibility": {
            "workspace_schema_versions": list(initializer.SUPPORTED_WORKSPACE_SCHEMA_VERSIONS),
            "research_yml_contract_versions": list(initializer.SUPPORTED_RESEARCH_YML_CONTRACTS),
        },
        "domain_pack_lifecycle": {
            "state_schema_version": DOMAIN_PACK_STATE_SCHEMA_VERSION,
            "refresh_schema_version": DOMAIN_PACK_REFRESH_SCHEMA_VERSION,
            "commands": list(DOMAIN_PACK_LIFECYCLE_COMMANDS),
            "bundled_packs": bundled_pack_metadata,
        },
        "orchestration_capabilities": {
            "managed_runner_ids": list(orchestration.managed_runner_names()),
            "external_protocol_commands": ["start", "next", "submit", "status", "abandon", "retire", "cleanup-claims"],
            "claim_retention": {
                "schema_version": 1,
                "owner": "package",
                "default": "read-only plan; explicit apply required",
                "retirement": "terminal session, no pending work, verified archive, permanent marker",
                "cleanup": "only matching owned live ledgers; archives, session evidence and locks retained",
                "payload_policies": ["retain"],
                "payload_erasure": "unsupported; delete-required refuses before writing",
                "limits": {"archive_files": 4096, "archive_bytes": 67108864},
            },
            "canonical_instruction_file": "AGENTS.md",
        },
        "library_api": {
            **operation_matrix(),
            "version": LIBRARY_API_VERSION,
            "surface": list(LIBRARY_API_SURFACE),
        },
        "required_asset_manifest": required_asset_manifest(),
        "verification_core": {
            "distribution": "evidence-wiki-core",
            "source_digest": installed_source_digest(starter_root / "scripts"),
        },
        "intake_profiles": qualified_packet_module.profiles(),
        "evidence_usage": {
            "state_environment": "EVIDENCE_WIKI_STATE_DIR",
            "authority_environment": "EVIDENCE_WIKI_AUTHORITY_FILE",
            "platform": "POSIX with no-follow directory descriptors and advisory file locking",
            "actions": ["initialize", "deposit", "authorize", "attest-availability", "revoke", "register"],
            "uses": ["retrieval", "training", "export"],
            "retention": ["host-managed"],
            "limits": {"state_bytes": 67108864, "events": 10000, "nodes": 4096,
                       "lineage_depth": 64, "revision_files": 256, "file_bytes": 16777216},
            "legacy_qa_export": "compatible only without usage declarations",
            "protected_query": "approved normalized bytes, in memory, current permission required",
            "protected_legacy_publication": "refused; requires approved artifact closure",
            "contract_document": "docs/evidence-usage.md",
        },
        "evidence_snapshots": {
            "contract": "evidence-snapshot-contract/v1",
            "temporal_mode": "current",
            "supported_contracts": ["evidence-snapshot-contract/v1", "evidence-snapshot-contract/v2", "evidence-snapshot-contract/v3", "evidence-snapshot-contract/v4"],
            "optional_execution_profiles": ["market-simulation/v1"],
            "historical_inputs": "per-generation cutoff over complete authorized ancestry; contract/v3",
            "historical_selection": "evidence-snapshot-selection/v2",
            "temporal_modes": ["current", "historical-audit", "historical-available"],
            "registration": "host-signed usage command with expected checkpoint and stable request ID",
            "required_uses": ["training", "export"],
            "retention": "host-managed",
            "limits": {"selected_revisions": 32, "source_revisions": 64, "lineage_nodes": 128,
                       "artifact_blobs": 512, "decoded_bytes": 8388608, "bundle_bytes": 16777216},
            "encoding": "canonical UTF-8 JSON with content-addressed base64 blobs",
            "offline_verification": "explicit independent trust bytes; historical bindings only",
            "current_use": "current host authority, registry and transitive revocations",
            "contract_document": "docs/evidence-snapshots.md",
        },
        "evidence_temporal": {
            "modes": ["current", "historical-audit", "historical-available"],
            "current_clock": "host-owned; no supplied cutoff or checkpoint",
            "historical_basis": "explicit cutoff and accepted immutable host checkpoint",
            "public_availability": "independently controlled host-selected availability attester and exact proof artifacts",
            "current_use": "current retrieval authority is mandatory; analysis never grants current-use approval",
            "limits": {"sources": 32, "revisions": 64, "lineage": 128, "artifact_bytes": 8388608,
                       "request_bytes": 262144, "facets": 32, "grounding": 128, "query_characters": 1024},
            "retrieval": "pure lexical ranking of qualified revisions; no persistent index or wiki reads",
            "contract_document": "docs/temporal-evidence.md",
        },
        "evidence_assessments": {
            "contract": "evidence-assessment/v1",
            "required_capabilities": ["assessment-refresh/v1", "current-usage-check/v1", "selected-publication/v1", "whole-envelope-attestation/v1"],
            "registration": "whole-envelope host assessment attestation; signed usage command with expected checkpoint and stable request ID",
            "current_use": "recomputed selected answers, source revisions, current permissions, validity and monotone invalidation",
            "dependency_coverage": "all workspace sources; bounded complete closure required",
            "refresh": "bounded resumable scan; changed source revisions are hints; signed compare-and-swap invalidation in the usage ledger",
            "external_action_authorized": False,
            "limits": {"questions": 32, "workspace_sources": 64, "source_ancestry": 128, "source_history_revisions": 64,
                       "artifact_bytes": 8388608, "assessments_per_refresh": 32, "changed_source_hints": 128, "request_bytes": 1048576},
            "contract_document": "docs/evidence-assessments.md",
        },
        "source_providers": {
            "discovery": list(provider_registry_module.DISCOVERY_PROVIDER_IDS),
            "acquisition": list(provider_registry_module.ACQUISITION_PROVIDER_IDS),
            "legacy_discovery_strategy_aliases": list(
                provider_registry_module.LEGACY_DISCOVERY_STRATEGY_IDS
            ),
        },
        "artifact_schemas": {
            "workspace_status": status_module.SCHEMA_VERSION,
            "question_intake": intake_module.SCHEMA_VERSION,
            "answer_export": export_module.SCHEMA_VERSION,
            "source_requests": source_requests_module.SCHEMA_VERSION,
            "fetch_sources": fetch_sources_module.SCHEMA_VERSION,
            "citation_verification": verify_citations_module.SCHEMA_VERSION,
            "quote_verification": verify_quotes_module.SCHEMA_VERSION,
            "discover_sources": discover_sources_module.SCHEMA_VERSION,
            "mcp_server": mcp_module.SCHEMA_VERSION,
            "question_claim": question_claim_module.SCHEMA_VERSION,
            "question_resolve": question_resolve_module.SCHEMA_VERSION,
            "run_state": "1.0",
            "orchestration_session": orchestration.ORCHESTRATION_SESSION_SCHEMA_VERSION,
            "orchestration_host_session": orchestration.ORCHESTRATION_HOST_SESSION_SCHEMA_VERSION,
            "orchestration_work_order": orchestration.ORCHESTRATION_WORK_ORDER_SCHEMA_VERSION,
            "orchestration_result": orchestration.ORCHESTRATION_RESULT_SCHEMA_VERSION,
            "orchestration_attempt": orchestration.ORCHESTRATION_ATTEMPT_SCHEMA_VERSION,
            "run_report": run_report_module.SCHEMA_VERSION,
            "coverage_manifest": coverage_manifest_module.SCHEMA_VERSION,
            "publication_readiness": publication_readiness_module.SCHEMA_VERSION,
            "selected_publication": "evidence-selected-publication/v1",
            "workspace_revision": "evidence-workspace-revision/v1",
            "execution_evidence": "execution-evidence/v1",
            "market_evidence": "market-evidence/v1",
            "evidence_authentication": "evidence-authentication/v1",
            "evidence_usage_state": "evidence-usage-state/v1",
            "evidence_usage_command": "evidence-usage-command/v1",
            "evidence_usage_grant": "evidence-usage-grant/v1",
            "evidence_snapshot": "evidence-snapshot/v1",
            "evidence_snapshot_manifest": "evidence-snapshot-manifest/v1",
            "evidence_snapshot_selection": "evidence-snapshot-selection/v1",
            "evidence_temporal_snapshot": "evidence-snapshot/v2",
            "evidence_temporal_snapshot_manifest": "evidence-snapshot-manifest/v2",
            "evidence_execution_snapshot": "evidence-snapshot/v3",
            "evidence_execution_snapshot_manifest": "evidence-snapshot-manifest/v3",
            "evidence_profiled_snapshot": "evidence-snapshot/v4",
            "evidence_profiled_snapshot_manifest": "evidence-snapshot-manifest/v4",
            "evidence_temporal_snapshot_selection": "evidence-snapshot-selection/v2",
            "evidence_scrub_receipt": "evidence-scrub-receipt/v1",
            "evidence_source_revision": "evidence-source-revision/v1",
            "evidence_temporal_source": "evidence-temporal-source/v1",
            "evidence_availability_receipt": "evidence-availability-receipt/v1",
            "evidence_temporal_request": "evidence-temporal-request/v1",
            "evidence_temporal_result": "evidence-temporal-result/v1",
            "evidence_assessment": "evidence-assessment/v1",
            "evidence_assessment_request": "evidence-assessment-request/v1",
            "evidence_assessment_check": "evidence-assessment-check/v1",
            "evidence_assessment_refresh": "evidence-assessment-refresh/v1",
            "evidence_assessment_refresh_request": "evidence-assessment-refresh-request/v1",
            "fleet_status": fleet_status_module.SCHEMA_VERSION,
            "error_envelope": script_errors_module.SCHEMA_VERSION,
        },
        "normalized_source_format": {
            "version": normalized_contract_module.NORMALIZED_FORMAT_VERSION,
            "accepted_versions": sorted(normalized_contract_module.ACCEPTED_NORMALIZED_FORMATS),
            "violation_codes": list(normalized_contract_module.VIOLATION_CODES),
            "normalizer": {
                "name": normalize_sources_module.NORMALIZER_NAME,
                "version": normalize_sources_module.NORMALIZER_VERSION,
            },
            "contract_document": normalized_contract_module.CONTRACT_DOCUMENT,
        },
        "artifact_schema_documents": public_orchestration_schema_documents(),
        "policy_vocabularies": policy_vocabularies,
        "policy_vocabulary_definitions": {
            "base": base_policy_definitions,
            "installed_domain_packs": installed_pack_policy_definitions,
            "merged": merged_policy_definitions,
        },
        "policy_rules": installed_pack_policy_rules,
    }
