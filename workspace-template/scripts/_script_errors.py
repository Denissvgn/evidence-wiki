#!/usr/bin/env python3
"""Shared fatal-error envelope helpers for workspace scripts."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

SCHEMA_VERSION = "1.0"

# Workspace scripts run on Linux and macOS. Importing this module refuses native
# Windows before a script has any effect; leaf modules that cannot import it raise
# the same line themselves.
PLATFORM_REFUSAL = (
    "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
)


def refuse_unsupported_platform(os_name: str) -> None:
    """Exit with :data:`PLATFORM_REFUSAL` when ``os_name`` names native Windows."""
    if os_name == "nt":
        raise SystemExit(PLATFORM_REFUSAL)


refuse_unsupported_platform(os.name)

_REMEDIATIONS = {
    'COVERAGE_INPUTS_CHANGED': 'Use the serialized coverage operation; recapture current inputs and prepare a fresh plan under its native lock.',
    'COVERAGE_WRITE_UNCERTAIN': 'Inspect and reconcile the manifest desired state before another write; retain uncertain artifacts.',
    'DRAFT_ADMISSION_INVALID': 'Use the current closed proposal contract and exact original/source bindings; retain unaccepted drafts.',
    'DRAFT_ADMISSION_REFUSED': 'Retain the last valid inventory and supply current exact original/source scope through serialized admission.',
    'DRAFT_ADMISSION_UNSUPPORTED': 'Select a supported original/source mapping in a new frozen run; preserve the existing inventory.',
    'INVENTORY_LIMIT': 'Select a smaller configured raw scope or explicitly increase the permitted finite record cap.',
    'INVENTORY_REQUEST_INVALID': 'Supply correctly typed inventory arguments and supported finite positive bounds.',
    'INVENTORY_SCOPE_INVALID': 'Keep configured inventory, lock and activity-log paths inside the selected workspace.',
    'OPERATION_CANCELLED': 'Preserve and reconcile earlier effects; cancellation does not establish rollback.',
    'OPERATION_CANCEL_UNKNOWN': 'Preserve uncertain cancellation and effects; reconcile within finite bounds without assuming execution stopped.',
    'OPERATION_CLOCK_REGRESSION': 'Restore a reliable host clock and reconcile against original stored deadlines; grant no fresh time.',
    'OPERATION_CONTROL_INVALID': 'Supply a current trusted host control with a finite timeout and an explicit UTC deadline.',
    'OPERATION_DEADLINE_EXCEEDED': 'Stop expired work and use separately bounded cleanup; do not renew the work deadline.',
    'OPERATION_PROCESS_BOUNDARY_UNSUPPORTED': 'Select an enforceable native process boundary; do not use an unbounded fallback.',
    'RUN_JOB_RESERVATION_INVALID': 'Reserve permitted work within frozen grants, budgets and the original deadline; do not renew its lease or policy.',
    'RUN_JOB_RESERVATION_PENDING': 'Reconcile the retained job and keep uncertain usage reserved before considering further work.',
    'RUN_JOURNAL_CHANGED': 'Recapture stable canonical bytes and reconcile the existing request before retrying.',
    'RUN_JOURNAL_LIMIT': 'Preserve retained history and select a supported bounded run; do not truncate history to satisfy a cap.',
    'RUN_JOURNAL_UNREADABLE': 'Restore readable canonical files from verified retained state; preserve history and reject worker-provided reconstruction.',
    'RUN_JOURNAL_UNSAFE': 'Use ordinary, unaliased canonical files and safe native parent paths.',
    'RUN_JOURNAL_UNSUPPORTED': 'Select a host supporting native anchored descriptor operations; do not bypass custody checks.',
    'SOURCE_BOUNDED_EXECUTION_UNSUPPORTED': 'Use supported native bounded normalization or a separately qualified bounded host executor.',
    'SOURCE_EXTRACTION_FAILED': 'Retain prior artifacts and diagnostics; correct the supported extraction condition within explicit bounds.',
    'SOURCE_INPUT_LIMIT': 'Select smaller authorized inputs or a permitted finite allowance before a new operation.',
    'SOURCE_NORMALIZATION_LIMIT': 'Select fewer supported sources or smaller payloads within finite normalization bounds.',
    'SOURCE_NORMALIZATION_REQUEST_INVALID': 'Supply the closed normalization request with valid selectors, booleans and supported finite bounds.',
    'SOURCE_SCOPE_INVALID': 'Keep source and generated paths in the workspace, preserve direct-original mappings, and avoid input/output overlap.',
    'WORKSPACE_PATH_REFUSED': 'Select ordinary, unaliased in-scope paths on a supported native platform; preserve existing artifacts.',
    'PLATFORM_UNSUPPORTED': 'Run EvidenceWiki on Linux or macOS; on Windows, use a Linux environment such as WSL2.',
    "COMPUTATION_BUSY": "Wait for the current computation writer to finish, inspect its result and request IDs, then retry without deleting locks or journals.",
    "COMPUTATION_REFUSED": "Inspect the computation reason, correct the declared inputs, expressions or clock selection, and evaluate again before applying any effect.",
    "RUN_CALLER_CONTEXT_CONFLICT": "Preserve the run and inspect its original owner, instructions and controls. Use that unchanged context or explicitly start new work after an authorized change; never rewrite the old binding.",
    'EVIDENCE_REVISION_INVALID': "Correct the selected scope or workspace input before retrying publication.",
    'EVIDENCE_REVISION_LIMIT': "Correct the selected scope or workspace input before retrying publication.",
    'EVIDENCE_REVISION_UNSAFE': "Correct the selected scope or workspace input before retrying publication.",
    'EVIDENCE_REVISION_UNSUPPORTED': "Correct the selected scope or workspace input before retrying publication.",
    'PUBLICATION_SELECTION_INVALID': "Correct the selected scope or workspace input before retrying publication.",
    'PUBLICATION_QUESTION_UNKNOWN': "Correct the selected scope or workspace input before retrying publication.",
    'PUBLICATION_CONFIG_INVALID': "Correct the selected scope or workspace input before retrying publication.",
    'PUBLICATION_SAFETY_REFUSED': "Correct the selected scope or workspace input before retrying publication.",
    'PUBLICATION_OUTPUT_INVALID': "Correct the selected scope or workspace input before retrying publication.",
    "EVIDENCE_REVISION_CHANGED": "Retry after workspace writers finish, using the current revision.",
    "DEPENDENCY_MISSING": "Install the missing runtime dependency and rerun the command.",
    "CONFIG_MISSING": "Run from an initialized workspace or pass --project-root to one.",
    "CONFIG_INVALID": "Fix research.yml so it is valid YAML and matches the workspace contract.",
    "WORKSPACE_UNREADABLE": "Check the workspace path and required starter files, then rerun the command.",
    "UPGRADE_WRITE_FAILED": (
        "Restore write access and free space for the target workspace, preview the same command with "
        "--dry-run, then retry the upgrade."
    ),
    "UPGRADE_PENDING_ORDER": (
        "Complete or fail the pending work order through the orchestration driver, or preserve the "
        "session for audit and start a fresh one after upgrading; then retry the upgrade once no driver "
        "is active."
    ),
    "PACKET_VALIDATOR_UNAVAILABLE": (
        "Follow the remedy the refusal names for its reason. Otherwise reinstall the pinned llm-wiki-engine "
        "version the message names, as ordinary files, with pip in the interpreter that runs the scripts, "
        "make its files readable, then restart the process and rerun the command."
    ),
    "UPGRADE_RETIRED_SCRIPT_CONFLICT": (
        "Move each named path out of scripts/, keeping a copy elsewhere if you need its contents, "
        "preview the same command with --dry-run, then retry the upgrade."
    ),
    "DOMAIN_PACK_INVALID": (
        "Fix the domain pack so it passes evidence-wiki pack validate, then rerun the command."
    ),
    "DOMAIN_PACK_UNTRACKED": (
        "Restore or align the installed pack tree and its research.yml name, version, and contract; "
        "then run evidence-wiki pack adopt, and refresh only after adoption succeeds."
    ),
    "DOMAIN_PACK_REFRESH_CONFLICT": (
        "Review the reported config: and file: targets, then rerun with a path-specific "
        "--keep-local or --accept-pack resolution for each conflict."
    ),
    "DOMAIN_PACK_STATE_INVALID": (
        "Restore domain-packs/.evidence-wiki-state.yml from a known-good backup or reinitialize "
        "the workspace before refreshing its domain pack."
    ),
    "DOMAIN_PACK_TRANSACTION_INCOMPLETE": (
        "Run a write-mode evidence-wiki pack command to recover the interrupted transaction; "
        "dry-run and doctor only report it."
    ),
    "DOMAIN_PACK_WRITE_FAILED": (
        "Restore write access and free space for the workspace, inspect any reported transaction, "
        "then retry the pack command."
    ),
    "MANIFEST_MISSING": "Run scripts/source_inventory.py --report to create sources/manifest.jsonl.",
    "MANIFEST_INVALID": "Fix malformed manifest JSONL or regenerate it with scripts/source_inventory.py --report.",
    "INVENTORY_CHECKSUM_REQUIRED": (
        "Add provenance sidecars with verified sha256 checksums or rerun without --require-checksum."
    ),
    "INVENTORY_CHECKSUM_MISMATCH": (
        "Replace the delivered source or provenance checksum after review, or rerun without --reject-mismatch."
    ),
    "BASELINE_MISSING": "Capture a baseline first with scripts/run_report.py baseline --output PATH.",
    "BASELINE_INVALID": (
        "Use a scripts/run_report.py baseline artifact or an unmodified question_status.py --format json document."
    ),
    "RUN_ID_REQUIRED": "Pass --run-id, or use run_controller.py start to create a new run.",
    "RUN_ID_INVALID": "Use a plain filename-safe run id such as run-2026-06-29T010203Z.",
    "RUN_EXISTS": "Choose a different --run-id or inspect the existing run under runs/<run_id>/.",
    "RUN_UNKNOWN": "List workspace runs under runs/ and choose an existing run id.",
    "RUN_STATE_INVALID": "Repair or restore runs/<run_id>/run-state.json before continuing the run.",
    "RUN_TRANSITION_INVALID": (
        "Move only to one of the run state's allowed_next_states."
    ),
    "RUN_TERMINAL": "Start a new run; terminal run states are not transitioned in place.",
    "RUN_NOT_STALE": "Wait for the run to exceed the threshold or use a larger stale-run threshold.",
    "RUN_ADOPT_THRESHOLD_REQUIRED": "Pass --if-stale-hours HOURS when adopting a run.",
    "RUN_ABANDON_THRESHOLD_REQUIRED": "Pass --if-stale-hours HOURS when abandoning a run.",
    "FINAL_VERDICT_REQUIRED": "Pass --final-verdict complete, blocked_on_sources, no_ship, or failed.",
    "EVENT_TYPE_INVALID": "Use a documented event type or a namespaced custom type such as custom.operator.note.",
    "EVENT_DATA_INVALID": "Pass --data-json as a JSON object or omit it.",
    # run_controller.py
    "BUDGET_EXCEEDED": (
        "Record an approved override with run_controller.py override-manual-url-budget --run-id RUN_ID "
        "--agent-id AGENT --new-limit N --override-reason TEXT --approved-by WHO, then retry the transition "
        "or finish command."
    ),
    "BUDGET_OVERRIDE_INVALID": (
        "Rerun override-manual-url-budget with --new-limit greater than the current manual URL delivery "
        "limit the message reports; an override only raises that budget, never lowers it."
    ),
    "RUN_ACADEMIC_PROVIDER_ACCOUNTING_EXISTS": (
        "Preserve the retained artifact for audit, choose a fresh run id, and start a new run. "
        "Do not truncate or replace provider accounting by hand."
    ),
    "RUN_COMPLETION_NOT_READY": (
        "Resolve every returned readiness finding and rerun finish, or close the run honestly with "
        "--final-verdict no_ship when that transition is legal."
    ),
    "RUN_COMPLETION_READINESS_INVALID": (
        "Restore scripts/publication_readiness.py from the starter with evidence-wiki upgrade so it returns "
        "a document carrying a string verdict, then rerun finish."
    ),
    "RUN_COMPLETION_READINESS_UNREADABLE": (
        "Reproduce the reported failure with scripts/publication_readiness.py --format json, fix the workspace "
        "state or dependency it names, then rerun finish."
    ),
    "RUN_EVENTS_INVALID": (
        "Preserve runs/<run_id>/events.jsonl, then restore a verified copy or repair the reported line or "
        "duplicate event id and run run_controller.py recover --run-id RUN_ID --agent-id AGENT "
        "before the next mutation."
    ),
    "RUN_EVENT_ID_CONFLICT": (
        "Preserve runs/<run_id>/events.jsonl and reconcile the two records that share the reported event id "
        "by hand; a committed event is never rewritten, so no command resolves the conflict for you."
    ),
    "RUN_MUTATION_RECOVERY_REQUIRED": (
        "Inspect runs/<run_id>/run-state.json and events.jsonl, then run run_controller.py recover --run-id "
        "RUN_ID --agent-id AGENT before attempting another mutation."
    ),
    "RUN_MUTATION_WRITE_FAILED": (
        "Restore write access or free space for the run directory, retain any generated .tmp artifact, then "
        "run run_controller.py recover --run-id RUN_ID --agent-id AGENT before retrying the mutation."
    ),
    "RUN_PENDING_EVENT_INVALID": (
        "Preserve runs/<run_id>/run-state.json for audit and restore a verified copy whose _pending_event is "
        "an object with a string event_id before rerunning run_controller.py recover --run-id RUN_ID "
        "--agent-id AGENT."
    ),
    "COVERAGE_REQUIRED": "Create or select a coverage manifest and pass only after required facets are covered.",
    "COVERAGE_REVISION_REQUIRED": "Use pack revision-status and explicitly migrate affected coverage before a new answer and review cycle.",
    "DOMAIN_PACK_REVISION_CONFLICT": "Preserve pending work and original criteria; finish or explicitly abandon it, then replan the revision.",
    "ORCHESTRATION_ABANDON_BLOCKED": "Recover pending submissions and explicitly finish or abandon the child before abandoning its parent.",
    "COVERAGE_BLOCKED": "Resolve blocked coverage facets with accepted sources or source requests before answering.",
    "COVERAGE_SOURCE_NOT_ACCEPTED": (
        "Cite and quote sources that a passing coverage facet accepted, or evaluate the named source for a facet "
        "with coverage_manifest.py set-facet --accepted-source-id."
    ),
    "COVERAGE_MANIFEST_INVALID": "Fix the coverage manifest YAML so it matches docs/coverage-manifest.md.",
    "COVERAGE_MANIFEST_EXISTS": "Use the existing manifest, choose another slug, or pass --force deliberately.",
    "COVERAGE_FACET_UNKNOWN": "Choose a facet_id present in the manifest.",
    "COVERAGE_POLICY_UNKNOWN": "Use one of the policy identifiers documented in docs/coverage-manifest.md.",
    "COVERAGE_TEMPLATE_INVALID": "Fix the declarative coverage template before initializing a manifest from it.",
    "QUERY_MISSING": "Provide one or more query terms.",
    "QUESTION_UNKNOWN": "Use a question slug that exists under wiki/questions/.",
    "REQUEST_UNKNOWN": "List requests with scripts/source_requests.py list --format json and choose an existing id.",
    # Two commands reach this code and the remediation has to answer both: recording an
    # attempt failure against a fulfilled request, and relinking one to a second source.
    # Written for the first alone, it told a caller that had attempted neither a failure nor
    # an attempt about failed attempts.
    "REQUEST_ALREADY_FULFILLED": (
        "A fulfilled request has evidence: it takes no failed attempt and cannot be relinked to another "
        "source. Open a new request if the delivered source turned out to be unusable."
    ),
    "ATTEMPT_FAILURE_CODE_INVALID": (
        "Use an acquisition-attempt failure code documented in docs/source-delivery.md."
    ),
    "REQUEST_KIND_INVALID": (
        "Use a built-in request kind, or a pack kind namespaced like pack:<pack-name>/<kind-id>."
    ),
    "REQUEST_KIND_UNDECLARED": (
        "Declare the kind under domain_pack.request_kinds in the active domain pack, or use a built-in kind."
    ),
    "REQUEST_SCOPE_INVALID": (
        "Pass scope pairs as key=value with a lowercase key, as documented in docs/source-delivery.md."
    ),
    "REQUEST_SCOPE_MISMATCH": (
        "Fulfil the request with a source whose provenance scope agrees with it, or open a request "
        "whose scope matches the delivered evidence."
    ),
    "REQUEST_SCOPE_MISSING": (
        "Stamp the delivered source's provenance sidecar with the request's scope keys, open a "
        "replacement request without a scope key the delivering side cannot derive, or rerun "
        "without --require-scope."
    ),
    "REQUEST_SCOPE_UNDECIDED": (
        "Declare a scope key that varies between the requests on this question, reopen them in "
        "separate calls, or rerun without --require-decisive-scope to accept the reported pairing."
    ),
    "FACET_SCOPE_CONFLICT": (
        "Link a request whose scope facet_id matches this facet, or open a new request for it."
    ),
    "SOURCE_REQUEST_FULFILL_DELEGATED": (
        "Fulfil or record an attempt against this request while executing the delegated acquisition work "
        "order that scopes it, or finish the active session first."
    ),
    "QUESTION_REOPEN_DELEGATED": (
        "Reopen this question while executing the work order that scopes it, or finish the active session first."
    ),
    "ORCHESTRATION_STATE_UNREADABLE": (
        "Restore the orchestration control tree under runs/; unreadable session state or order "
        "claims cannot authorize a mutation."
    ),
    # orchestration_controller.py
    #
    # Where a raise site passes its own ``remediation=``, that string wins and the entry
    # here restates it so the two doors cannot drift. Where the site relies on this table,
    # the entry is written for the conditions those default sites actually report.
    "ORCHESTRATION_ID_INVALID": (
        "Use a filename-safe orchestration id of at most 160 characters, or let orchestrate start generate "
        "one. If the refused id came from a persisted work order, restore that work order instead of "
        "starting a new session."
    ),
    "ACTION_ID_INVALID": (
        "Pass submit --action-id exactly the action id next returned. If the controller derived or read back "
        "the refused id, restore the retained work order, or start a fresh orchestration under a shorter "
        "orchestration id."
    ),
    "ORCHESTRATION_EXISTS": "Resume or inspect that session, or start with another id.",
    "ORCHESTRATION_UNKNOWN": "Inspect runs/orchestrations/ or start a session.",
    "ORCHESTRATION_STATE_INVALID": (
        "Restore the controller-owned artifact the message names (session, work order, control-repair marker, "
        "or trusted-input fingerprint) from trusted recovery material. If no clean copy exists, preserve the "
        "session for audit and start a fresh orchestration."
    ),
    "ORCHESTRATION_EVENTS_INVALID": (
        "Restore the exact retained runs/orchestrations/<orchestration_id>/events.jsonl from trusted recovery "
        "material; if no clean copy exists, preserve the session for audit and start a fresh orchestration. "
        "Do not hand-edit the append-only event log to clear the refusal."
    ),
    "ORCHESTRATION_OWNER_MISMATCH": "Retry with the owning agent_id or start a separately owned session.",
    "ORCHESTRATION_RETIRED": (
        "Preserve the retired session, archives, locks and retirement marker. Start a new orchestration "
        "for new work; retirement is permanent."
    ),
    "ORCHESTRATION_RETENTION_UNSAFE": (
        "Retain the evidence and resolve the reported state before retrying retirement or cleanup; "
        "preserve all locks and retirement markers."
    ),
    "ORCHESTRATION_DRIVER_BUSY": (
        "Retry after the holder's call completes, or serialize drivers host-side; status polling never "
        "requires this lock. Pass --driver-wait-seconds SECONDS to wait instead of refusing."
    ),
    "ORCHESTRATION_UPGRADE_IN_PROGRESS": (
        "Wait for the workspace upgrade holding .locks/upgrade.lock to finish, then retry the same command; "
        "the refused call wrote nothing."
    ),
    "ORCHESTRATION_WRITE_FAILED": "Restore workspace write access or free space, then retry the idempotent command.",
    "ORCHESTRATION_WORKSPACE_UNSAFE": (
        "Resolve the reported health or validation findings, then request the same next action again. If the "
        "message names a question file, first replace any link or special file under the questions directory "
        "with a stable singly linked regular file."
    ),
    "ORCHESTRATION_PROVIDER_POLICY_CHANGED": (
        "Restore the research.yml provider authorization this session started under, or "
        "preserve the session for audit and start a new orchestration."
    ),
    "ORCHESTRATION_WORKSPACE_HEALTH_CHANGED": (
        "Preserve the session for audit and start a fresh orchestration once the reported "
        "workspace findings are repaired; replaying the same action cannot succeed."
    ),
    "ORCHESTRATION_DELEGATION_CHANGED": (
        "Restore the research.yml orchestration: section this session started under, or start a new session "
        "under the new declaration."
    ),
    "ORCHESTRATION_CONTROL_REPAIR_REQUIRED": (
        "Inspect the retained attempt and quarantine, restore the issued state, then run managed orchestrate "
        "resume with --acknowledge-control-repair."
    ),
    "ORCHESTRATION_TRUSTED_INPUT_UNSAFE": (
        "Replace links or special files with bounded regular files/directories under the trusted workspace "
        "inputs, then retry. Keep generated research output under its documented writable paths."
    ),
    "ORCHESTRATION_TRUSTED_INPUT_CHANGED": (
        "Restore the issued static inputs and retry the same pending action. If the change was intentional, "
        "start a new orchestration session from the updated workspace instead of editing parent state."
    ),
    "ORCHESTRATION_LEGACY_ACTION_UNBOUND": (
        "Preserve the pending action and its evidence; explicitly retire the parent through its owner. "
        "Start new work under current reviewed criteria. Missing historical bindings cannot be invented."
    ),
    "WORK_ORDER_INVALID": (
        "Restore the exact controller-owned work order under "
        "runs/orchestrations/<orchestration_id>/work-orders/ and resume the same action, or preserve the "
        "session for audit and start a fresh orchestration. Never hand-write a work order."
    ),
    "ACTION_NOT_PENDING": "Call next and submit the returned action id.",
    "RESULT_UNREADABLE": (
        "Pass submit --result-file a path that exists and is readable, then resubmit the same action id."
    ),
    "RESULT_INVALID": (
        "Return exactly schema_version, action_id, outcome, a bounded summary, and an artifacts list of "
        "workspace-relative paths."
    ),
    "RESULT_CONFLICT": "Treat the accepted result as immutable; do not overwrite it.",
    "ORCHESTRATION_POSTCONDITION_FAILED": (
        "Finish the same persisted action and resubmit it without changing the action id. If the message "
        "names an unreadable, unsafe, or changed workspace artifact, repair that artifact first; "
        "resubmission re-reads it."
    ),
    "ORCHESTRATION_RESEARCH_BASELINE_UNAVAILABLE": (
        "Preserve this orchestration for audit and start a fresh orchestration session from the current "
        "workspace state. Do not hand-edit the retained work order or infer a baseline after worker "
        "execution."
    ),
    "ORCHESTRATION_DISCOVERY_BASELINE_UNAVAILABLE": (
        "Preserve this orchestration for audit and start a fresh orchestration session from the current "
        "workspace state. Do not hand-edit the retained work order or infer candidate creation after "
        "execution."
    ),
    "ORCHESTRATION_CANDIDATE_REVIEW_BASELINE_UNAVAILABLE": (
        "Preserve this orchestration for audit and start a fresh orchestration session from the current "
        "workspace state. Do not infer which candidate selections occurred after execution."
    ),
    "ORCHESTRATION_ACQUISITION_BASELINE_UNAVAILABLE": (
        "Preserve this orchestration for audit and start a fresh orchestration session from the current "
        "workspace state. Do not infer question transitions or matching evidence after worker execution."
    ),
    "ORCHESTRATION_IMMUTABILITY_BASELINE_UNAVAILABLE": (
        "Preserve this orchestration for audit and start a fresh orchestration session from the current "
        "workspace state. Never bind raw or manifest digests after worker execution."
    ),
    "ORCHESTRATION_INTEGRITY_BASELINE_INVALID": (
        "Restore the exact controller-owned sidecar from trusted recovery material, or preserve the "
        "orchestration for audit and start a fresh session. Do not infer it from current workspace state."
    ),
    "ORCHESTRATION_INTEGRITY_BASELINE_CHANGED": (
        "Restore the protected baseline exactly or preserve this session and start a fresh one."
    ),
    "ORCHESTRATION_SCOPE_EXCEEDED": (
        "Archive or split the record store the message names, then start a safely bounded action. The guards "
        "cap record and file counts as well as the 8 MiB scope sidecar and the 256 KiB public work order."
    ),
    "ORCHESTRATION_SCOPE_INVALID": (
        "Repair the reported record store (evidence manifest, candidate store, source-request store, or "
        "lifecycle audit) so every record is canonical JSON carrying a unique, non-empty, bounded id, then "
        "rerun the refused next or submit."
    ),
    "CANDIDATE_STORE_INVALID": (
        "Fix sources/discovery/candidates.jsonl, or the configured "
        "integrations.discovery.candidate_store_path, so every line is a JSON object with a unique bounded "
        "candidate_id and a lowercase lifecycle state."
    ),
    "SOURCE_REQUESTS_INVALID": (
        "Fix sources/source-requests.jsonl so every line is a JSON object; its sibling "
        "sources/source-request-attempts.jsonl is append-only audit, so restore that file rather than "
        "rewriting it."
    ),
    "ARTIFACT_PATH_INVALID": (
        "Bring the reported path back under the project root: correct the research.yml setting that points "
        "outside it, or replace a symlinked or mounted workspace subtree with a real directory."
    ),
    "SOURCE_UNKNOWN": "Run scripts/source_inventory.py --report and choose a source id present in the manifest.",
    "QUESTION_BLOCKERS_UNFULFILLED": (
        "Fulfil every blocking request with normalized evidence through its owning acquisition flow, "
        "then retry reopening the question. Preserve existing request and claim audit records."
    ),
    "EVIDENCE_USAGE_REFUSED": (
        "Provide current host authorization for the exact sanitized revision and requested use."
    ),
    "EVIDENCE_SNAPSHOT_REFUSED": (
        "Check the declared selection, independent authority and current host registration before retrying."
    ),
    "EVIDENCE_TEMPORAL_REFUSED": (
        "Check the bounded request, immutable source clocks, host checkpoint and independent authority."
    ),
    "EVIDENCE_ASSESSMENT_REFUSED": (
        "Check the bounded request, current source revisions, assessment authority and host checkpoint."
    ),
    "NORMALIZATION_PROFILE_UNSUPPORTED": (
        "Use a producer that supports the retained HTML classification revision; preserve the existing record "
        "and originals. Force cannot downgrade an unsupported revision."
    ),
    "SOURCE_NOT_NORMALIZABLE": (
        "The manifest holds this source but no extractor in this package handles it. Check its kind and "
        "raw_paths with scripts/source_inventory.py --report, or write the record by hand to the contract "
        "in docs/normalized-source-format.md and check it with scripts/normalize_verify.py --source-id ID. "
        "Nothing was written; drop the id from the selection to normalize the rest."
    ),
    "TOOLING_MISSING": "Restore or upgrade the workspace scripts from the starter.",
    "INTAKE_TOTAL_CAP_EXCEEDED": (
        "Resolve, defer, reject, or raise run.max_open_questions_total after reviewing the workspace backlog."
    ),
    "INTAKE_RATE_LIMITED": "Retry after the intake window expires or raise run.max_intake_per_hour deliberately.",
    "INTAKE_FIELD_TOO_LONG": (
        "Shorten question, text, summary, context, or metadata fields before retrying intake."
    ),
    "INTAKE_BATCH_TOO_LARGE": "Submit a smaller MCP intake batch or raise run.max_mcp_intake_batch_questions deliberately.",
    "HANDOFF_SIGNATURE_INVALID": (
        "Use the configured handoff secret to sign the handoff block, or unset the secret to keep unsigned mode."
    ),
    "LOCK_UNAVAILABLE": (
        "Retry after the other writer exits, use a filesystem that supports locks, "
        "or set EVIDENCE_WIKI_SINGLE_WRITER=1 only for an operator-controlled single-writer run."
    ),
    "ACQUISITION_DISABLED": (
        "Set integrations.acquisition.enabled: true, choose allowed providers, "
        "and rerun from an explicit fetch workflow."
    ),
    "ACQUISITION_PROVIDER_DISABLED": (
        "Add the provider to integrations.acquisition.providers or choose an enabled provider."
    ),
    "PROVIDER_NOT_REGISTERED": (
        "Install a distribution that registers the provider under the evidence_wiki.acquisition_providers "
        "or evidence_wiki.discovery_providers entry-point group, or remove the id from the research.yml "
        "provider list."
    ),
    "PROVIDER_REGISTRATION_INVALID": (
        "Upgrade or fix the named distribution so its provider declares allowed_domains, terms_urls, "
        "license_inference, and a supported provider_api_version, or remove the provider from research.yml "
        "until it does."
    ),
    "PROVIDER_REQUEST_INVALID": (
        "Rewrite the request document as a single JSON object the provider accepts, using the reason the "
        "provider reported, then rerun the command."
    ),
    "PROVIDER_PLAN_INVALID": (
        "Upgrade the provider so its planned requests are HTTPS, carry only declared credential "
        "placeholders in headers, and stay within the per-command request cap."
    ),
    "ACQUISITION_DOMAIN_NOT_DECLARED": (
        "Request a URL whose host the provider declares in allowed_domains, or install a provider "
        "version that declares that host."
    ),
    "ACQUISITION_PROVIDER_RATE_LIMITED": (
        "Wait for the provider's declared rate-limit window to clear, then rerun with fewer requests "
        "or raise integrations.acquisition.max_downloads_per_run after reviewing provider limits."
    ),
    "PROVIDER_ACCOUNTING_ARGUMENT_INVALID": (
        "Fix the reservation arguments: pass an existing run directory, a positive request count, "
        "and a rate-limit declaration of the documented shape."
    ),
    "PROVIDER_ACCOUNTING_LEDGER_INVALID": (
        "Preserve the run's provider-request ledger for audit and start a fresh run. A damaged ledger "
        "is never treated as an empty budget."
    ),
    "PROVIDER_ACCOUNTING_WRITE_FAILED": (
        "Restore write access and free space for the run directory, then rerun the command."
    ),
    "DISCOVERY_DISABLED": (
        "Set integrations.discovery.enabled: true in research.yml to opt in. "
        "Discovery still performs no network I/O until a provider transport is implemented."
    ),
    "DISCOVERY_NETWORK_ERROR": "Retry later, check network access, or lower request volume.",
    "DISCOVERY_RESPONSE_INVALID": "Retry later or inspect the provider response outside the workspace.",
    # discover_sources.py
    "DISCOVERY_PROVIDER_DISABLED": (
        "Add the provider to integrations.discovery.providers or choose an enabled discovery route."
    ),
    "DISCOVERY_RUN_ID_REQUIRED": "Pass the exact --run-id from the work order.",
    "DISCOVERY_RUN_ID_INVALID": "Pass a filename-safe active run id.",
    "DISCOVERY_RUN_UNKNOWN": "Start a fresh run or choose an existing active run.",
    "DISCOVERY_RUN_TERMINAL": "Start a fresh run; terminal run artifacts are immutable.",
    "DISCOVERY_RUN_STATE_INVALID": "Restore verified run state or start a fresh run before retrying.",
    "DISCOVERY_RUN_RECOVERY_REQUIRED": (
        "Recover the run with run_controller.py recover --run-id <run-id>, then retry discovery."
    ),
    "ACADEMIC_PROVIDER_ACCOUNTING_UNINITIALIZED": (
        "Preserve the run for audit and start a fresh run; never create the marker or an empty ledger by hand."
    ),
    "ACADEMIC_PROVIDER_ACCOUNTING_INVALID": (
        "Restore the exact trusted marker and ledger, or start a fresh run."
    ),
    "ACADEMIC_PROVIDER_REQUEST_LEDGER_INVALID": (
        "Restore the provider-call ledger from a trusted backup or start a fresh run; do not reset it."
    ),
    "ACADEMIC_PROVIDER_REQUEST_BUDGET_EXCEEDED": "Start a new run or deliberately raise the reviewed budget.",
    "ACADEMIC_PROVIDER_REQUEST_LEDGER_WRITE_FAILED": (
        "Restore workspace write access and retry; no provider call was authorized."
    ),
    "ARXIV_RATE_LIMITED": (
        "Wait for the provider window, reduce the request rate, and resume the retained action."
    ),
    "SEARCH_PROVIDER_DISABLED": (
        "Configure integrations.discovery.search with a fixture, command, or http provider."
    ),
    "SEARCH_PROVIDER_FAILED": "Check the configured command/fixture path and rerun.",
    "SEARCH_STORE_INVALID": (
        "Restore sources/discovery/search-proposals.jsonl from a backup, or move it away and propose again. An "
        "approval in a restored file may have been used since: reject every approved search before you run one. "
        "Do not repair the file by hand."
    ),
    "SEARCH_STORE_NOT_WRITTEN": (
        "Restore write access or free space, look at the status with scripts/propose_searches.py list, then repeat "
        "the command. The file is as it was before."
    ),
    "SEARCH_PROPOSAL_UNKNOWN": "Use an id that scripts/propose_searches.py list shows.",
    "SEARCH_HAS_NO_SERVICE": (
        "Search yourself and deliver what you find, or allow a fitting service in "
        "integrations.discovery.providers and propose again."
    ),
    "SEARCH_ALREADY_DECIDED": "Run scripts/propose_searches.py list and act on the status it shows.",
    "SEARCH_NOT_APPROVED": (
        "Ask a person to approve the search with scripts/propose_searches.py approve. An approval counts for one "
        "sending, so a search that was sent needs a new one."
    ),
    "SEARCH_SERVICE_CHANGED": (
        "Restore the settings of the service, or propose again and have the new proposal approved."
    ),
    "SEARCH_REQUEST_DIFFERS": "Report this as a defect. The request was not sent and the approval was not used.",
    "SEARCH_SESSION_ACTIVE": (
        "Finish the managed session or wait for its end. Then a person can approve the search and send it."
    ),
    "PROVIDER_FAILED": (
        "Pass a readable local fixture path for the discover_sources.py standards provider; that route "
        "reads explicit fixture snapshots only and never performs live standards-registry discovery."
    ),
    "REQUEST_NOT_OPEN": (
        "Pass an open source request id, or record a new request with source_requests.py add for the "
        "remaining evidence gap; a fulfilled request is never reopened."
    ),
    "CANDIDATE_UNKNOWN": "List candidates with discover_sources.py candidates list and choose an existing id.",
    "CANDIDATE_STATE_INVALID": (
        "Repair the record in sources/discovery/candidates.jsonl so its lifecycle_state, status, and "
        "lifecycle_schema_version match one canonical state and the current lifecycle contract version "
        "documented in docs/source-discovery.md."
    ),
    "CANDIDATE_STATE_STALE": (
        "Re-read the candidate's current state with discover_sources.py candidates list, then rerun the "
        "same candidates command with --expected-state set to that state, and only if the lifecycle "
        "state machine still permits the intended change from it."
    ),
    "CANDIDATE_TRANSITION_INVALID": (
        "Target a state the envelope's details.allowed_states lists, with candidates transition "
        "--to-state or by acting on a candidate whose current state permits select or reject. The "
        "terminal states rejected, fetched, and superseded are never reopened."
    ),
    "CANDIDATE_CORRELATION_CONFLICT": (
        "Repeat the same candidates command with the value the candidate already records for the "
        "conflicting field, which the envelope's details name alongside the requested one, or act on "
        "another candidate. A --superseded-by-candidate-id replacement must be a different candidate "
        "that is not already rejected or superseded."
    ),
    "JURISDICTION_INVALID": (
        "Fix the profile the message names in sources/jurisdictions.yml so it matches the profile schema "
        "in docs/source-discovery.md, then confirm with discover_sources.py jurisdictions validate."
    ),
    "JURISDICTION_UNKNOWN": (
        "Run discover_sources.py jurisdictions list and pass a --jurisdiction id it reports, or add that "
        "profile to sources/jurisdictions.yml and confirm it with discover_sources.py jurisdictions validate."
    ),
    "GITHUB_AUTH_REQUIRED": (
        "Set a valid GITHUB_TOKEN in the process environment and rerun, "
        "or unset an invalid token to use unauthenticated discovery."
    ),
    "GITHUB_RATE_LIMITED": (
        "Retry later, lower --max-results, or set GITHUB_TOKEN in the process environment for a higher rate limit."
    ),
    "ACQUISITION_LIMIT_EXCEEDED": (
        "Lower the requested count, or start a new run when this run has already spent its "
        "downloads, or raise max_downloads_per_run after reviewing provider limits."
    ),
    "ARXIV_ID_INVALID": "Pass a versioned post-2007 arXiv id such as 2601.00001v1.",
    "ACQUISITION_NETWORK_ERROR": "Retry later, check network access, or lower request volume.",
    "ACQUISITION_RESPONSE_INVALID": (
        "Retry later or inspect the provider response outside the workspace; when the message "
        "names the transport adapter rather than the response, fix the adapter instead."
    ),
    "ACQUISITION_URL_UNSAFE": "Use an HTTPS URL with a public hostname.",
    "ACQUISITION_DOMAIN_NOT_ALLOWED": (
        "Add the reviewed domain to integrations.acquisition.web.allowed_domains or choose another URL."
    ),
    "ACQUISITION_REDIRECT_UNSAFE": "Use a source URL whose redirects stay on reviewed public HTTPS domains.",
    "ACQUISITION_REDIRECT_LIMIT": "Use the canonical final HTTPS URL or review the redirect chain manually.",
    "ACQUISITION_DNS_FAILED": "Retry after DNS is healthy or acquire the source manually after review.",
    "ACQUISITION_STATUS_UNEXPECTED": "Use a source URL that returns a successful 2xx response.",
    "ACQUISITION_MIME_UNEXPECTED": "Use an endpoint that serves the expected media type; do not retain an error page.",
    "ACQUISITION_TLS_FAILED": (
        "Use an endpoint with a valid, trusted TLS certificate chain."
    ),
    "ACQUISITION_CONTENT_TOO_LARGE": "Raise the reviewed byte cap or acquire a smaller source artifact.",
    "ACQUISITION_ARCHIVE_UNSAFE": "Reject the archive or inspect it manually outside the workspace.",
    "ACQUISITION_TARGET_EXISTS": "Move or review the existing raw evidence before retrying the download.",
    "OPENALEX_ID_INVALID": "Pass an explicit OpenAlex work id from resolve output or a DOI.",
    "OPENALEX_RESOLUTION_UNCERTAIN": (
        "Inspect candidates manually, then use openalex get --id-or-doi with an explicit OpenAlex ID or DOI."
    ),
    "OPENALEX_AUTH_REQUIRED": "Set OPENALEX_API_KEY in the process environment and rerun the command.",
    "OPENALEX_RATE_LIMITED": "Retry later, reduce request volume, or set OPENALEX_API_KEY for a larger usage budget.",
    "OPENALEX_PDF_UNAVAILABLE": (
        "Choose another OpenAlex work or deliver the paper manually with a provenance sidecar."
    ),
    # fetch_sources.py
    #
    # Each entry below is aligned with the remediation its raise site already passes
    # inline, so the string a CLI operator reads and the string a library host gets
    # from ``remediation_for`` say the same thing. Where one code is raised from
    # several sites with per-case wording, the entry generalizes those cases rather
    # than picking one of them.
    "ACQUISITION_RUN_ID_REQUIRED": "Pass --run-id for the active run that owns this acquisition.",
    "ACQUISITION_RUN_ID_INVALID": "Use a filename-safe active run id from runs/<run-id>/run-state.json.",
    "ACQUISITION_RUN_UNKNOWN": "Start the run with run_controller.py or pass an existing active --run-id.",
    "ACQUISITION_RUN_TERMINAL": "Start a new run before acquiring additional evidence.",
    "ACQUISITION_RUN_STATE_INVALID": (
        "Repair or recover the retained run-state artifact before acquiring more evidence."
    ),
    "ACQUISITION_RUN_RECOVERY_REQUIRED": (
        "Run run_controller.py recover --run-id RUN_ID before retrying acquisition."
    ),
    "ACQUISITION_PATH_UNSAFE": (
        "Choose a canonical workspace-relative path under raw/ without symlinked ancestors. "
        "When a registered provider supplied the offending artifact filename, fix that distribution "
        "to return a plain filename inside the target root."
    ),
    "ACQUISITION_RECOVERY_REQUIRED": (
        "Retry through the acquisition command so the marker-backed output is quarantined safely."
    ),
    "ACQUISITION_RECOVERY_FAILED": (
        "Preserve the marker-backed output, restore write access, and retry. "
        "Do not promote it into evidence manually."
    ),
    "ACQUISITION_MARKER_INVALID": (
        "Preserve the marker and payload for operator review; do not promote or delete raw evidence "
        "automatically."
    ),
    "ACQUISITION_COMMIT_INCOMPLETE": (
        "Retry the acquisition; marker-backed incomplete output will be quarantined first."
    ),
    "ACQUISITION_WRITE_FAILED": (
        "Restore write access or free space, preserve the hidden partial and marker, then retry so "
        "marker-backed output can be quarantined safely."
    ),
    "ACQUISITION_METADATA_MISSING": (
        "Write the --standards-metadata file before acquiring the web snapshot."
    ),
    "ACQUISITION_METADATA_UNREADABLE": (
        "Check the workspace-relative path and file permissions, then retry."
    ),
    "ACQUISITION_METADATA_INVALID": "Fix the standards metadata file to contain one mapping object.",
    "ACQUISITION_DATE_METADATA_INVALID": (
        "Pass the flagged date in its documented form: a YYYY-MM-DD date, a four-digit "
        "--valid-for-year, or a start/end --validity-period. Omit any date flag you cannot verify."
    ),
    "ACQUISITION_ARCHIVE_LIMIT_EXCEEDED": (
        "Reject the archive or inspect it manually outside the workspace."
    ),
    "GITHUB_ARCHIVE_BUDGET_EXCEEDED": (
        "Start a new run or raise the reviewed GitHub archive byte budget."
    ),
    "GITHUB_ARCHIVE_TOO_LARGE": (
        "Raise integrations.acquisition.github.max_archive_bytes after review, or capture a smaller ref."
    ),
    "GITHUB_REPO_INVALID": (
        "Pass exactly one of --repo owner/repo or --url, and a valid --ref for archive downloads."
    ),
    "GITHUB_NOT_FOUND": (
        "Verify the owner/repo and ref exist and are readable with the current token."
    ),
    "GITHUB_RELEASE_UNAVAILABLE": (
        "Choose a repository or tag with a published release, or capture a source archive instead."
    ),
    "OPENALEX_RESOLUTION_AMBIGUOUS": (
        "Inspect candidates manually, then use openalex get --id-or-doi with an explicit OpenAlex ID or DOI."
    ),
    "SIDECAR_MISSING": (
        "Run source_inventory.py to refresh provenance paths or reacquire the source."
    ),
    "SIDECAR_INVALID": "Repair the sidecar or reacquire the source.",
    "SOURCE_NOT_FOUND": (
        "Run source_inventory.py or pass a source id from sources/manifest.jsonl."
    ),
    "NOT_IMPLEMENTED": "Use a command whose provider transport is implemented, or add the missing adapter first.",
    "CLAIM_HELD": "Use claim --steal --if-older-than for orchestrator-mediated stale-claim recovery.",
    "CLAIM_NOT_STALE": "Wait until the claim is stale or use a larger --if-older-than threshold.",
    "STEAL_THRESHOLD_REQUIRED": "Pass --if-older-than HOURS together with --steal.",
    "STEAL_FLAG_REQUIRED": "Pass --steal when using --if-older-than.",
    "STEAL_NOT_APPLICABLE": "Remove --steal when claiming an open question.",
    "STATUS_NOT_CLAIMABLE": "Only open questions can be claimed unless stealing a stale in_progress claim.",
    "STATUS_NOT_RELEASABLE": "Only in_progress claims held by the same agent are releasable.",
    "STATUS_NOT_RESOLVABLE": "Choose an open or in-progress question; terminal statuses are not rewritten.",
    "QUESTION_NOT_CLAIMED": "Claim the question first or pass --allow-unclaimed for an explicit unclaimed resolution.",
    "ANSWER_SOURCE_REQUIRED": "Pass at least one --source-id or use --allow-uncited for an explicit uncited answer.",
    "ANSWER_PAGE_INVALID": "Pass a workspace-relative answer page under the configured wiki root.",
    "ANSWER_PAGE_MISSING": "Create the answer page under the wiki root before resolving the question as answered.",
    "GROUNDING_REQUIRED": (
        "Add a grounding frontmatter list whose entries each carry claim, source_id, and exactly one "
        "form of evidence: quote (with optional location_hint) or anchor with pointer and expected."
    ),
    "GROUNDING_INVALID": (
        "Fix the grounding frontmatter so each entry has a non-empty claim and source_id plus exactly "
        "one form: a non-empty quote, or an anchor whose pointer and expected are both present."
    ),
    "GROUNDING_QUOTE_INVALID": "Revise the grounding quote to match normalized source content, or normalize the cited source first.",
    "GROUNDING_ANCHOR_INVALID": (
        "Point each failed anchor at a field the cited record's structured view holds, and state that "
        "field's value in expected; re-normalize the source if it carries no structured view yet."
    ),
    "GROUNDING_FILE_INVALID": (
        "Write the grounding file as YAML or JSON carrying a top-level 'grounding:' list, or a bare "
        "list of entry mappings; use 'grounding: []' to clear a question's grounding."
    ),
    "GROUNDING_VERIFIER_REQUIRED": "Pass --verified-by AGENT_ID when writing quote-verification metadata.",
    "REQUEST_NOT_LINKED": "Link the source request to this question slug before using it to block the question.",
    "RESOLUTION_REASON_INVALID": "Pass a non-empty reason for blocked, deferred, or rejected outcomes.",
    "VALUE_INVALID": "Pass non-empty option values.",
    "SLUG_INVALID": "Pass a non-empty question slug without path separators.",
    "SLUG_UNKNOWN": "Use a question slug that exists under wiki/questions/.",
    "PAGE_INVALID": "Fix the question page frontmatter and rerun the command.",
    # question_resolve.py / coverage_manifest.py
    "STATUS_NOT_REOPENABLE": "Reopen only blocked questions.",
    "SOURCE_NOT_NORMALIZED": "Inventory and normalize the delivered source before reopening.",
    "COVERAGE_CLAIM_PROBE_INVALID": (
        "Record only method_or_artifact_existence probes with claim_verdict unconfirmed, "
        "arXiv and OpenAlex results, zero exact matches, and the required limitation text."
    ),
    "REVIEWER_INVALID": (
        "Pass a non-empty --reviewer value to approve, or --reviewed-by to review. The agent that wrote the answer "
        "or proposed the search cannot accept it, so name a different reviewer."
    ),
    "REVIEW_POLICY_UNKNOWN": (
        "Pass --policy with one identifier from the question's human_review_policies; "
        "scripts/question_status.py --format json lists each question's human_review_pending_policies."
    ),
    "REVIEW_VERDICT_INVALID": "Pass --verdict accepted or --verdict rejected.",
    "REVIEW_NOTICES_MISMATCH": (
        "Read the notices that the refusal shows, then pass --notices with the id of each to "
        "scripts/question_resolve.py review. Only that command accepts a retraction."
    ),
    "RETRACTION_LOOKUP_DISABLED": (
        "A person turns on integrations.retractions.enabled and .allow_network in research.yml; "
        "without --live, scripts/check_retractions.py reports what is stored."
    ),
    "RETRACTION_STORE_INVALID": (
        "Repair sources/retractions.jsonl or restore it from a copy, then look up again; a retraction may be "
        "hidden in what cannot be read."
    ),
    "REVIEW_ALREADY_RECORDED": (
        "Reviews are append-only, so the accepted entry stands: review one of the question's still-pending "
        "policies instead. To overturn the acceptance, record --verdict rejected for the policy named in "
        "this refusal, which returns the question to open for rework."
    ),
    "STATUS_NOT_REVIEWABLE": (
        "Review only a question in human_review; scripts/question_status.py lists those under Pending Human Review."
    ),
    "STATUS_NOT_APPROVABLE": (
        "Approve only a question in human_review; scripts/question_status.py lists those under Pending Human Review."
    ),
    "AGENT_ID_INVALID": "Pass a non-empty --agent-id value.",
}


def json_mode_requested(argv: list[str] | None, *, default_json: bool = False) -> bool:
    """Return True when argv requests JSON/JSONL machine output."""
    args = list(sys.argv[1:] if argv is None else argv)
    for index, arg in enumerate(args):
        if arg == "--dry-run":
            return True
        if arg == "--format" and index + 1 < len(args) and args[index + 1] in {"json", "jsonl"}:
            return True
        if arg in {"--format=json", "--format=jsonl"}:
            return True
    return default_json


def classify_error_code(message: str) -> str:
    text = message.strip()
    lower = text.lower()
    if text == PLATFORM_REFUSAL:
        return "PLATFORM_UNSUPPORTED"
    if "pyyaml is required" in lower:
        return "DEPENDENCY_MISSING"
    if "pypdf" in lower and "pdf text extraction requires" in lower:
        return "DEPENDENCY_MISSING"
    if "pdftotext" in lower and ("poppler" in lower or "pdf text extraction requires" in lower):
        return "DEPENDENCY_MISSING"
    if text.startswith("Missing config:") or text.startswith("Missing research.yml:"):
        return "CONFIG_MISSING"
    if text.startswith("Invalid config:") or text.startswith("Invalid research.yml:"):
        return "CONFIG_INVALID"
    if text.startswith("Missing manifest:"):
        return "MANIFEST_MISSING"
    if "Invalid JSONL" in text and "manifest" in lower:
        return "MANIFEST_INVALID"
    if "Invalid manifest record" in text:
        return "MANIFEST_INVALID"
    if "strict checksum mode" in lower and "unverified provenance checksum" in lower:
        return "INVENTORY_CHECKSUM_MISMATCH"
    if "strict checksum mode" in lower and "missing verified checksum" in lower:
        return "INVENTORY_CHECKSUM_REQUIRED"
    if text.startswith("Missing baseline file:"):
        return "BASELINE_MISSING"
    if text.startswith("Invalid baseline JSON") or text.startswith("Baseline must be"):
        return "BASELINE_INVALID"
    if text == "Provide one or more query terms.":
        return "QUERY_MISSING"
    if text.startswith("Unknown question slug:"):
        return "QUESTION_UNKNOWN"
    if text.startswith("Unknown request id:"):
        return "REQUEST_UNKNOWN"
    # Two refusals, one state, and until now only one of them was classified. The
    # `record-attempt-failure` guard writes the `Request already fulfilled:` prefix below;
    # the `fulfill` relink guard writes `Request <id> is already fulfilled by source ...`,
    # which matches no prefix here and used to fall through to the `WORKSPACE_UNREADABLE`
    # tail -- non-recoverable, remediated as "check the workspace path and required starter
    # files". An honest refusal of a relink was reported to hosts as a broken workspace they
    # must not retry. The clause that was meant to catch it matched "already fulfilled by a
    # different source id", a string this package has never raised.
    if text.startswith("Request already fulfilled:") or "is already fulfilled by source" in lower:
        return "REQUEST_ALREADY_FULFILLED"
    # The same trap the paragraph above describes: a claim ledger the command cannot read is
    # unreadable *orchestration* state, and falling through to the tail would report it as a
    # broken workspace and tell the caller to check its starter files.
    if text.startswith("Unreadable order claims:"):
        return "ORCHESTRATION_STATE_UNREADABLE"
    if text.startswith("Unknown attempt failure code:"):
        return "ATTEMPT_FAILURE_CODE_INVALID"
    if text.startswith("Unknown source id:"):
        return "SOURCE_UNKNOWN"
    # A named source the manifest does hold but this package cannot extract. Distinct from
    # SOURCE_UNKNOWN because the repairs are opposite -- there the id is wrong, here the id
    # is right and the record's kind has no extractor -- and distinct from the
    # WORKSPACE_UNREADABLE fallback it used to reach, which is non-recoverable and tells a
    # host the workspace is broken when one delivery simply is not normalizable here.
    if text.startswith("Source id is not eligible for normalization:"):
        return "SOURCE_NOT_NORMALIZABLE"
    if text.startswith("Missing sibling workspace script:") or text.startswith("Cannot load sibling workspace script:"):
        return "TOOLING_MISSING"
    if text.startswith("Missing packaged script:") or text.startswith("Cannot load packaged script:"):
        return "TOOLING_MISSING"
    if text.startswith("Intake total cap exceeded:"):
        return "INTAKE_TOTAL_CAP_EXCEEDED"
    if text.startswith("Intake rate limit exceeded:"):
        return "INTAKE_RATE_LIMITED"
    if text.startswith("Intake field length exceeded:"):
        return "INTAKE_FIELD_TOO_LONG"
    if text.startswith("Intake batch too large:"):
        return "INTAKE_BATCH_TOO_LARGE"
    if "handoff signature" in lower:
        return "HANDOFF_SIGNATURE_INVALID"
    if "workspace lock" in lower or "lock_unavailable" in lower:
        return "LOCK_UNAVAILABLE"
    if "grounding" in lower and "required" in lower:
        return "GROUNDING_REQUIRED"
    if "grounding" in lower and ("quote" in lower or "verify" in lower):
        return "GROUNDING_QUOTE_INVALID"
    if "grounding" in lower:
        return "GROUNDING_INVALID"
    if "Acquisition is disabled" in text:
        return "ACQUISITION_DISABLED"
    if "Discovery is disabled" in text:
        return "DISCOVERY_DISABLED"
    if "integrations.acquisition.providers" in text and "not listed" in lower:
        return "ACQUISITION_PROVIDER_DISABLED"
    if "integrations.acquisition.max_downloads_per_run" in text and "exceeds" in lower:
        return "ACQUISITION_LIMIT_EXCEEDED"
    if "not implemented" in lower:
        return "NOT_IMPLEMENTED"
    if "research.yml" in lower or "workspace-system.yml" in lower:
        return "CONFIG_INVALID"
    return "WORKSPACE_UNREADABLE"


# Codes for which retrying the same call is never meaningful: the refusal reports a state
# conflict or a corrupt artifact, not an input a caller can correct and resend. Mirrored in
# ``src/evidence_wiki/errors.py``; `test_non_recoverable_codes_are_mirrored` pins the pair.
#
# The recoverability audit added five. Each was previously answered *both* ways across its own raise sites —
# `ORCHESTRATION_STATE_INVALID` three ways across 25 — so a host branching on `recoverable`
# retried some occurrences of one code and not others, with nothing in the envelope
# explaining the difference. Declaring them here rather than annotating every site keeps
# the answer in one place, which is what made the divergence possible.
NON_RECOVERABLE_CODES = frozenset(
    {
        'COVERAGE_WRITE_UNCERTAIN',
        'DRAFT_ADMISSION_INVALID',
        'DRAFT_ADMISSION_REFUSED',
        'DRAFT_ADMISSION_UNSUPPORTED',
        'INVENTORY_LIMIT',
        'INVENTORY_REQUEST_INVALID',
        'INVENTORY_SCOPE_INVALID',
        'OPERATION_CANCELLED',
        'OPERATION_CANCEL_UNKNOWN',
        'OPERATION_CLOCK_REGRESSION',
        'OPERATION_CONTROL_INVALID',
        'OPERATION_DEADLINE_EXCEEDED',
        'OPERATION_PROCESS_BOUNDARY_UNSUPPORTED',
        'PLATFORM_UNSUPPORTED',
        'RUN_JOB_RESERVATION_INVALID',
        'RUN_JOB_RESERVATION_PENDING',
        'RUN_JOURNAL_LIMIT',
        'RUN_JOURNAL_UNREADABLE',
        'RUN_JOURNAL_UNSAFE',
        'RUN_JOURNAL_UNSUPPORTED',
        'SOURCE_BOUNDED_EXECUTION_UNSUPPORTED',
        'SOURCE_EXTRACTION_FAILED',
        'SOURCE_INPUT_LIMIT',
        'SOURCE_NORMALIZATION_LIMIT',
        'SOURCE_NORMALIZATION_REQUEST_INVALID',
        'SOURCE_SCOPE_INVALID',
        'WORKSPACE_PATH_REFUSED',
        "CLAIM_HELD",
        "CLAIM_NOT_STALE",
        "CANDIDATE_STORE_INVALID",
        "ORCHESTRATION_OWNER_MISMATCH",
        "ORCHESTRATION_RETIRED",
        "ORCHESTRATION_LEGACY_ACTION_UNBOUND",
        "RUN_CALLER_CONTEXT_CONFLICT",
        "COMPUTATION_REFUSED",
        "ORCHESTRATION_STATE_INVALID",
        "PROVIDER_REGISTRATION_INVALID",
        "WORKSPACE_UNREADABLE",
        'EVIDENCE_REVISION_INVALID',
        'EVIDENCE_REVISION_LIMIT',
        'EVIDENCE_REVISION_UNSAFE',
        'EVIDENCE_REVISION_UNSUPPORTED',
        'PUBLICATION_SELECTION_INVALID',
        'PUBLICATION_QUESTION_UNKNOWN',
        'PUBLICATION_CONFIG_INVALID',
        'PUBLICATION_SAFETY_REFUSED',
        'PUBLICATION_OUTPUT_INVALID',

    }
)


def default_recoverable(error_code: str) -> bool:
    return error_code not in NON_RECOVERABLE_CODES


def remediation_for(error_code: str) -> str:
    return _REMEDIATIONS.get(error_code, "Read the message, fix the input or workspace state, and rerun the command.")


def error_envelope(
    error_code: str,
    message: str,
    *,
    recoverable: bool | None = None,
    remediation: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    envelope: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "error_code": error_code,
        "message": message,
        "recoverable": default_recoverable(error_code) if recoverable is None else recoverable,
        "remediation": remediation if remediation is not None else remediation_for(error_code),
    }
    if details:
        envelope["details"] = details
    return envelope


class ScriptRefusal(Exception):
    """A refused operation, raised by a script's ``run_<op>`` library seam.

    Every wrapped script has two callers. ``main`` renders a refusal as the JSON
    error envelope on stderr plus a process exit code; an embedding host calls
    the ``run_<op>`` seam in-process and wants the same refusal as an exception
    it can catch. This is the one refusal type both callers share, so a seam
    never prints and ``main`` never has to reinvent what a refusal means.

    ``to_envelope`` delegates to :func:`error_envelope`, so the envelope a host
    reads off this exception and the envelope the CLI writes to stderr are built
    by exactly one code path and cannot drift apart.
    """

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        exit_code: int,
        recoverable: bool | None = None,
        remediation: str | None = None,
        details: dict[str, Any] | None = None,
        text_line: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.exit_code = int(exit_code)
        self.recoverable = recoverable
        self.remediation = remediation
        self.details = details
        # Text mode is not JSON: there a refusal is one human-readable stderr line.
        # `refused (CODE): message` is the form every coded refusal in this package
        # already prints, so it is the default. A refusal recovered from a
        # ``SystemExit`` message prints the bare message instead, because that is
        # what ``handle_system_exit`` has always printed and the seam rewrite must
        # not change a single byte of it.
        self.text_line = text_line if text_line is not None else f"refused ({error_code}): {message}"

    @classmethod
    def from_system_exit(
        cls,
        exc: SystemExit,
        *,
        exit_code: int,
        error_code: str | None = None,
        recoverable: bool | None = None,
        remediation: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> ScriptRefusal:
        """Convert a ``SystemExit(str)`` funnel into this refusal, as ``handle_system_exit`` would.

        A ``SystemExit`` that carries no message is process control rather than a
        refusal, and is re-raised untouched — the same choice ``handle_system_exit``
        makes, kept here so a seam gets it right without repeating the check. So is
        one that already is a refusal, whose code and details must survive: Python
        3.14 fills ``code`` with the message of a class that also derives from
        ``SystemExit``, so that field cannot tell the two apart.
        """
        if is_refusal(exc) or not isinstance(exc.code, str):
            raise exc
        message = exc.code
        return cls(
            error_code or classify_error_code(message),
            message,
            exit_code=exit_code,
            recoverable=recoverable,
            remediation=remediation,
            details=details,
            text_line=message,
        )

    def to_envelope(self) -> dict[str, Any]:
        """Return the fatal-error envelope for this refusal."""
        return error_envelope(
            self.error_code,
            self.message,
            recoverable=self.recoverable,
            remediation=self.remediation,
            details=self.details,
        )


def emit_error(
    message: str,
    *,
    json_mode: bool,
    error_code: str | None = None,
    recoverable: bool | None = None,
    remediation: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    if json_mode:
        code = error_code or classify_error_code(message)
        print(
            json.dumps(
                error_envelope(
                    code,
                    message,
                    recoverable=recoverable,
                    remediation=remediation,
                    details=details,
                ),
                indent=2,
                sort_keys=False,
            ),
            file=sys.stderr,
        )
    else:
        print(message, file=sys.stderr)


def is_refusal(exc: object) -> bool:
    """Recognize a :class:`ScriptRefusal` by shape rather than by class identity.

    ``_workspace_module_loader`` isolates every sibling stem on each load,
    ``_script_errors`` included, so each workspace script gets its *own*
    ``ScriptRefusal`` class object::

        cov = load_workspace_module(d, "coverage_manifest")
        exp = load_workspace_module(d, "export_answers")
        cov._script_errors.ScriptRefusal is exp.ScriptRefusal   # False

    A refusal raised inside one script is therefore not an ``isinstance`` of the
    ``ScriptRefusal`` another script imported, and ``except ScriptRefusal`` across
    that boundary would catch nothing while reading as though it handled the case.

    ``except ScriptRefusal`` stays correct for refusals a module raises *itself* --
    which is what every seam and every ``main`` catches, and why this is a latent
    hazard rather than a live bug. At a cross-script boundary use either the
    sibling's own attribute (``except sibling.SomeError``, which names the class
    object that actually exists on the other side) or this predicate, which does
    not depend on class identity at all.
    """
    return callable(getattr(exc, "to_envelope", None)) and isinstance(getattr(exc, "error_code", None), str)


def emit_refusal(refusal: object, *, json_mode: bool) -> int:
    """Render one refusal exactly as ``main`` always rendered it and return its exit code.

    This is the whole catch arm a wrapped ``main`` needs::

        except ScriptRefusal as refusal:
            return emit_refusal(refusal, json_mode=json_mode)

    Any object :func:`is_refusal` accepts renders here too: the attributes read
    below are the shape that predicate tests for, so a refusal that crossed a
    module-isolation boundary needs no conversion to be emitted.
    """
    if not is_refusal(refusal):
        raise TypeError("Expected a canonical refusal with an envelope and error code.")
    supplied = refusal.to_envelope()
    if type(supplied) is not dict:
        raise TypeError("A canonical refusal envelope must be an object.")
    envelope = dict(supplied)
    code = envelope.get("error_code") or refusal.error_code
    message = envelope.get("message")
    if message is None:
        message = getattr(refusal, "message", None)
    if message is None:
        message = str(refusal)
    if type(code) is not str or not code or type(message) is not str:
        raise TypeError("A canonical refusal requires string error code and message fields.")
    recoverable = envelope.get("recoverable")
    if recoverable is None:
        recoverable = getattr(refusal, "recoverable", None)
    if recoverable is None:
        recoverable = default_recoverable(code)
    remediation = envelope.get("remediation")
    if remediation is None:
        remediation = getattr(refusal, "remediation", None)
    if remediation is None:
        remediation = remediation_for(code)
    if type(recoverable) is not bool or type(remediation) is not str:
        raise TypeError("A canonical refusal requires boolean recoverability and string remediation.")
    envelope.update(error_code=code, message=message, recoverable=recoverable, remediation=remediation)
    if envelope.get("schema_version") is None:
        envelope["schema_version"] = SCHEMA_VERSION
    if envelope.get("details") is None:
        details = getattr(refusal, "details", None)
        if details is None:
            envelope.pop("details", None)
        else:
            envelope["details"] = details
    if "details" in envelope and type(envelope["details"]) is not dict:
        raise TypeError("Canonical refusal details must be an object.")
    exit_code = getattr(refusal, "exit_code", None)
    if exit_code is None:
        exit_code = envelope.get("exit_code", 2)
    if type(exit_code) is not int:
        raise TypeError("Canonical refusal exit code must be an integer.")
    if json_mode:
        print(json.dumps(envelope, indent=2, sort_keys=False), file=sys.stderr)
    else:
        text_line = getattr(refusal, "text_line", None)
        if text_line is None:
            text_line = envelope.get("text_line")
        if text_line is None:
            text_line = f"refused ({code}): {message}"
        if type(text_line) is not str:
            raise TypeError("Canonical refusal text output must be a string.")
        print(text_line, file=sys.stderr)
    return exit_code


def handle_system_exit(
    exc: SystemExit,
    *,
    json_mode: bool,
    default_exit_code: int,
    error_code: str | None = None,
    recoverable: bool | None = None,
    remediation: str | None = None,
    details: dict[str, Any] | None = None,
) -> int:
    if is_refusal(exc):
        return emit_refusal(exc, json_mode=json_mode)
    if not isinstance(exc.code, str):
        raise exc
    emit_error(
        exc.code,
        json_mode=json_mode,
        error_code=error_code,
        recoverable=recoverable,
        remediation=remediation,
        details=details,
    )
    return default_exit_code
