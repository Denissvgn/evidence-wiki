# Orchestrator Handoff Contract

This document defines the machine-to-machine boundary between an external orchestrator (a planner or parent agent) and a research workspace. Every integration point is a deterministic CLI command with versioned, machine-readable output. No step requires reading or writing wiki Markdown from outside the workspace.

This document is the canonical contract (schemas, error codes, artifact shapes). The executable playbook that walks a PM/parent agent through this lifecycle — deploy, seed questions, drive or delegate the run loop, route blocked sources, and collect cited results — is the `research-orchestrate` skill. Locate it with `evidence-wiki orchestrator-guide` (it ships with the package and is never copied into a workspace).

## Lifecycle Overview

1. **Preflight**: check runner capabilities with `evidence-wiki doctor --format json`.
2. **Negotiate**: check supported contract and schema versions with `evidence-wiki contract`.
3. **Deploy**: create the workspace non-interactively with explicit discovery and acquisition provider allow-lists when network routes are required.
4. **Inject questions**: add validated question batches with `evidence-wiki questions add` or `scripts/intake_questions.py`.
5. **Orchestrate**: use `evidence-wiki orchestrate run --runner codex|claude`, or drive `start` / `next` / `submit` / `status` from another agent host. The parent may preserve several immutable child runs while discovery and acquisition close source gaps.
6. **Poll status**: read `evidence-wiki orchestrate status` for the parent and `scripts/workspace_status.py` for the artifact-derived workspace verdict, budgets, and stop reasons.
7. **Collect results**: after a fresh `ship` verdict, read `runs/orchestrations/<orchestration_id>/answers.json` or call `scripts/export_answers.py`; no external wiki Markdown parsing is required.

Manual local-file delivery remains supported, but it is an alternative input
path—not a prerequisite for a provider-enabled orchestration that starts with an
empty `raw/` directory.

## Harness Support Levels

The package exposes three deliberately different levels of harness support:

- **Managed adapters:** Codex and Claude Code can be selected for package-owned
  `run` and `resume` execution. EvidenceWiki owns their capability preflight,
  fixed invocation, isolation, result decoding, and durable recovery.
- **External protocol:** OpenCode, Pi, Aider, Gemini CLI, and other harnesses
  can be driven by an external host through `start`, `next`, `submit`, and
  `status`. They are not package-managed runners.
- **Instruction compatibility:** any worker can execute an issued order when
  given the canonical `AGENTS.md` and the selected workspace skill.
  `CLAUDE.md` only points Claude-style discovery to `AGENTS.md`.

The external host owns OS- or container-level process isolation; isolation
from user configuration, plugins, and MCP servers; single-driver coordination;
and replay of the unchanged pending action after a crash. It must translate
harness output into the bounded `orchestration_result` document and let the
controller verify real workspace postconditions. OpenCode and Pi integrations
must extract that document from their JSON event streams rather than submit a
transcript or free-form final message.

The durable parent protocol publishes `orchestration_session`,
`orchestration_work_order`, `orchestration_result`, and
`orchestration_attempt` schema version `1.0` through `evidence-wiki contract`.
Work orders contain only stable IDs, a phase
and workspace skill, one child `run_id`, bounded scope and budgets, the effective
provider policy, workspace-relative inputs, structured postconditions, and a
lease. Results contain exactly `schema_version`, `action_id`, `outcome`,
`summary`, and workspace-relative `artifacts`. See
[orchestration.md](orchestration.md) for persistence, idempotency, recovery, and
runner safety details.

The parent keeps canonical `session.json`, `events.jsonl`, `work-orders/`,
`work-results/`, controller-owned `trusted-inputs/` and `answers.json`, bounded
host `attempts/`, transient private `.host-results/`, never-submittable
`quarantine/`, and a private managed-host lock below
`runs/orchestrations/<orchestration_id>/`. The durable repair anchor is stored
separately at `runs/orchestration-guards/<orchestration_id>.json`, so parent-tree
replacement cannot erase the gate. Attempt records use the
published `orchestration_attempt` version 1.0 schema and contain safe IDs,
phase, runner, timestamps, status, hashes, and an error code; they never contain
prompts, transcripts, diagnostics, credentials, or absolute paths. Quarantine
is conditional: the host creates it only when a schema-valid worker result
exists before tripwire-protected control drift is detected.

For every non-verification action, `trusted-inputs/` also contains
`<action_id>-scope-baseline.json`. The public work order exposes only its
workspace-relative path, SHA-256 digest, and bounded field/entry counts. The
controller validates and hydrates this private pre-action record in memory;
workers never own or rewrite it. Sidecars are capped at 8 MiB and persisted
work orders at 256 KiB.

The bounded semantic baseline is named the **tripwire-protected controls**. It
covers the workspace contract and instructions (`research.yml`,
`workspace-system.yml`, `AGENTS.md`, `CLAUDE.md`, `README.md`, and `.gitignore`),
`scripts/`, `skills/`, `docs/`, and the current parent-session tree. The runner
sandbox separately keeps `.git/`, `.codex/`, `.claude/`, `.agents/`, `.venv/`,
`venv/`, and `runs/orchestration-guards/` as preventive-only read-only roots.
Those roots remain non-writable, but the host does not recursively content-hash
them into the bounded tripwire. The repair guard is therefore both host-owned
and outside the parent tree whose expected fingerprint it retains.

Managed Codex execution requires Codex CLI 0.138 or newer so EvidenceWiki can
select its named `evidence_wiki_worker` custom permission profile. Managed
Claude requires `bubblewrap` and `socat` on
Linux/WSL2, or `sandbox-exec` and `touch` on macOS. The package host checks isolation before a worker launches
and returns `RUNNER_ISOLATION_UNAVAILABLE` if it cannot keep
`runs/orchestrations/<orchestration_id>/` host-owned. Direct protocol hosts must
provide the equivalent boundary themselves. Workers must not invoke
`evidence-wiki orchestrate` or write parent session, event, work-order,
work-result, or answer-export files.

Workers must not start daemons, hooks, background jobs, or detached
subprocesses; every process started for one work order must finish within that
action. The managed host cleans up the runner's initial process group, but that
cleanup is not containment for hostile processes that deliberately escape or
detach. An operator-controlled container or equivalent lifecycle boundary is
required when a deployment will execute untrusted process trees.

One package-managed host owns a parent session for its complete run or resume
window. A concurrent managed driver exits with
`ORCHESTRATION_ALREADY_RUNNING` before a worker starts. That lock is host-layer
and window-scoped: one managed host holds it from preflight to teardown.

Inside and outside that window, the workspace enforces the single-driver rule
itself, per controller invocation.
`start`, `next`, and `submit` each hold
`runs/orchestrations/<orchestration_id>/.locks/session.lock` for the duration
of the call; a second driver that finds it held is refused with
`ORCHESTRATION_DRIVER_BUSY`, exit code `6`, and a `details.holder` block naming
the holder's `agent_id` (or `null`), `pid`, `hostname`, `command`, and
`acquired_at`. The refusal is immediate and writes nothing. A host that wants
the bounded wait this replaced passes `--driver-wait-seconds SECONDS` to any of
the three commands; the default `0` refuses immediately. `status` takes no lock
and never blocks, so read-only polling is always safe.

That per-invocation lock does not relieve an external protocol host of
coordinating its own driver against a managed one. It is scoped to a single
call and cannot see the gap *between* a managed host's controller calls, so an
external `next` or `submit` slipped into that gap is not refused — it is the
interleaving the rule forbids. Detecting interleaving across the `next` →
`submit` span would require a session lease, which is deliberately future work;
what exists today is a post-hoc audit trail: the `action_issued` and
`action_completed` entries in `events.jsonl` carry a `driver` block in their
`data` — `pid`, `hostname`, and `agent_id` when the command supplied one —
naming the process that wrote them. Nothing reads that block back to decide
whether a write is allowed; it exists so an interleaving that slipped through
is legible afterwards instead of inferred from timestamps.

After an interruption, recovery follows this exact order: accepted canonical
result; clean validated host-staged result; replay the same persisted action.
Only the last checkpoint starts a fresh worker. The worker checks recorded postconditions before new
mutations and reports already-materialized artifacts instead of duplicating
them; the controller still verifies those artifacts. No recovery path requires a human-authored result document. A tripwire-protected control failure
quarantines a schema-valid unsubmitted result when one exists and leaves changed
paths in place for inspection—there is no automatic restore or rollback. The
host records the durable repair requirement in
`runs/orchestration-guards/<orchestration_id>.json`. Managed
resume is gated until the operator restores the parent state and passes
`--acknowledge-control-repair`; direct controller `next` and `submit` calls are
gated independently while that marker remains required.

Each work order has an absolute lease. Before a fresh worker starts, the host
caps its timeout to the remaining lease time as well as the configured action,
budget, and lease-duration limits. `ORCHESTRATION_LEASE_INVALID` rejects a
malformed expiry, `ORCHESTRATION_LEASE_EXPIRED` rejects an expired lease before
launch, and `ORCHESTRATION_LEASE_ACTIVE` refuses to overlap a retained
`running` attempt for the same lease attempt. After expiry, managed resume asks
the controller to increment the lease attempt and replay the same action ID.

`outcome` describes execution of the work order, not the child run's readiness
verdict. When a research work order creates source requests and correctly ends
its child run as `blocked_on_sources`, submit `outcome: completed` so the parent
can route discovery and acquisition. Submit `blocked` when the current bounded
attempt cannot progress. For every non-acquisition action, and for an
acquisition action whose candidate remains `selected`, the controller sets the
parent to `paused`, retains the same pending action, and replays it on `resume`.
A repairable missing dependency or other retryable tooling/provider condition
must use that path.

A definitive candidate-specific acquisition failure uses the canonical
`selected` → `failed` transition and its one new audit event, then also submits
`blocked`. The controller completes only that route action and continues
planning for another selected, reviewable, or discoverable route. It alone sets
the parent to terminal `blocked_on_sources`, and only after artifact-derived
route exhaustion. Submit `failed` only when execution is unrecoverable and the
entire parent should terminate as `failed`.

### Delegated Acquisition Fields

A workspace declaring `orchestration.acquisition: delegated` (see
[research-yml.md](research-yml.md)) adds two optional fields to the published
work-order document and three to the session document. All five are additive at
schema version `1.0`: an artifact without them is a providers-mode artifact,
which is what every artifact issued before delegated acquisition existed is.

| Artifact | Field | Meaning |
|---|---|---|
| work order | `acquisition_mode` | `providers` or `delegated`. Absent means `providers`. |
| work order | `assigned_agent_id` | The acquirer this order is addressed to. Distinct from `agent_id`, which stays the session owner: being addressed does not grant the right to drive the protocol, and `next`/`submit` still accept only the owner. |
| session | `acquisition_mode`, `acquirer_agent_id` | The posture frozen at `start`. |
| session | `max_attempts_per_request` | Attempts, counted within this session, before a request is retired. |

A delegated acquisition order carries an empty `candidate_ids` scope and the
`research-acquire-delegated` skill. Its result reports per-request outcomes
nowhere: the controller reads them from the workspace itself, because an
assertion in a summary is not evidence. Every scoped request must end the action
with a fulfilment **or** a recorded attempt failure naming that action, so a
**partial** batch submits `completed`. Submit `blocked` only when the action
claimed nothing and changed nothing at all — unlike the provider path, a
delegated `blocked` tolerates no partial delivery.

Inside the pending order the source-request store and the question pages are
frozen, so a fulfilment is not something the acquirer writes.
`source_requests.py fulfill` and `question_resolve.py reopen` file a claim at
`runs/order-claims/<orchestration_id>/<action_id>.json` instead: the request
stays `open` with a null `source_id`, the question stays `blocked`, and both
commands report `contingent: true`. The controller commits the claims during the
verification pass that accepts the submission, so the ledger — not the store — is
what says which request this action fulfilled with which source, and a refused or
`failed` submission commits nothing. `record-attempt-failure` is not contingent:
it writes the append-only attempt audit durably, and that audit is where the
controller reads per-request failures.

When a delegated session retires every open request it terminates
`blocked_on_sources` with a reason beginning with the stable prefix
`Delegated acquisition exhausted its attempts for every open source request`,
and its `session_finished` event carries
`data.exhausted_requests` mapping each request id to its last failure code.
Match the prefix or read the map; do not parse the rest of the sentence.

High-stakes questions can also carry facet-level answerability state in
`sources/coverage/<slug>.yml`. The schema is documented in
[coverage-manifest.md](coverage-manifest.md); later tooling evaluates those
manifests before resolving covered questions as answered. Academic method or
artifact existence facets may include `claim_probe` metadata when bounded
arXiv/OpenAlex searches did not confirm a claim; those probes keep the coverage
verdict `blocked` until an accepted source exists and must not be summarized as
global nonexistence.

## Reference Fixture

The repository-level fixture `tests/fixtures/chain-handoff/` is the canonical
golden integration for this contract. `tests/test_chain_handoff_e2e.py`
deploys it into `/tmp`, delivers synthetic example.org evidence, injects a
mid-run question, exercises blocked-source routing, generates a run report,
and exports cited answers with the handoff `task_id` intact.

## Step 0: Environment Preflight

Before deploying or running an unattended workspace loop, query the runner:

```bash
evidence-wiki doctor --format json
```

After deployment, run the workspace-local wrapper from the workspace root:

```bash
python3 scripts/doctor.py --format json
```

The JSON report includes per-check `ok`, `degraded`, or `missing` statuses for
Python, PyYAML, pypdf, `pdftotext`, git, workspace write permissions, and
contract metadata. Required failures, such as missing PyYAML, missing pypdf, or
Python older than 3.14, return a non-zero exit. pypdf is the portable canonical
PDF backend installed by pip. The Poppler compatibility backend is optional
and explicit; its `pdftotext` check includes system-package guidance, and its
absence does not disable the default pypdf path. If
`sources.pdf_extractor: poppler` selects it, missing `pdftotext` becomes a
required failure and doctor exits non-zero before orchestration.

## Step 1: Contract Negotiation

Before deploying or upgrading, query the installed package:

```bash
evidence-wiki contract
```

The output is JSON. This abridged example omits the large
`artifact_schema_documents` mapping, which is described immediately below:

```json
{
  "schema_version": "1.0",
  "package": "evidence-wiki",
  "package_version": "1.0.0",
  "starter_version": "1.0.0",
  "starter_schema_version": "0.1",
  "compatible_research_yml_contract": "0.1",
  "profile_schema_versions": ["0.1"],
  "source_providers": {
    "discovery": [
      "arxiv", "openalex", "github", "search", "standards",
      "standards:iso-open-data", "standards:eu-product-requirements",
      "standards:uk-geospatial-register", "standards:nist"
    ],
    "acquisition": ["arxiv", "openalex", "github", "web"],
    "legacy_discovery_strategy_aliases": ["legal", "authors", "companions"]
  },
  "artifact_schemas": {
    "workspace_status": "1.0",
    "question_intake": "1.0",
    "answer_export": "1.1",
    "source_requests": "1.0",
    "citation_verification": "1.0",
    "publication_readiness": "1.1",
    "coverage_manifest": "1.0",
    "orchestration_session": "1.0",
    "orchestration_work_order": "1.0",
    "orchestration_result": "1.0",
    "orchestration_attempt": "1.0",
    "mcp_server": "1.0",
    "error_envelope": "1.0"
  },
  "policy_vocabularies": {
    "evidence_paths": [
      "academic_method_existence",
      "github_implementation",
      "legal_current_figure",
      "official_guidance",
      "product_requirement_profile",
      "standards_registry_reference",
      "vendor_product_spec"
    ],
    "artifact_kinds": [
      "release_metadata",
      "repository_metadata",
      "source_archive"
    ],
    "source_policy": [
      "academic_indexed",
      "canonical_repository",
      "domain_pack_allowed",
      "manual_review_required",
      "official_primary",
      "official_standards_registry",
      "official_vendor",
      "openalex_or_arxiv",
      "primary_or_official",
      "standards_body_primary"
    ],
    "freshness_policy": [
      "current_legal_figure",
      "current_product_spec",
      "current_product_requirement",
      "current_standard_reference",
      "manual_review",
      "no_staleness_check",
      "publication_identity",
      "release_snapshot"
    ],
    "identity_policy": [
      "citation_id_resolves",
      "none",
      "official_domain_match",
      "origin_url_matches_candidate",
      "registry_entry_matches_product_requirement",
      "repo_ref_resolves",
      "standard_designation_matches_registry"
    ]
  }
}
```

Compatibility policy:

- An orchestrator must only submit setup profiles whose `schema_version` appears in `profile_schema_versions`.
- Before `evidence-wiki upgrade`, compare the workspace's `workspace-system.yml` `compatible_research_yml_contract` with the value reported here; upgrade only when they match.
- `artifact_schemas` remains the compact schema-version map for every machine-readable artifact the workspace tooling emits. `artifact_schema_documents` additionally contains complete Draft 2020-12 JSON Schema documents for `orchestration_session`, `orchestration_work_order`, `orchestration_result`, and `orchestration_attempt`; external protocol hosts should validate controller output against those documents before use. A minor package upgrade never changes a published artifact schema without bumping its version; orchestrators should pin parsers to the major version of each artifact schema and follow each published document's `additionalProperties` policy.
- `policy_vocabularies` lists the allowed evidence policy identifiers for coverage manifests and domain-pack coverage templates. Human-readable definitions live in [evidence-policies.md](evidence-policies.md).
- `contract.compatible_research_yml_contract` in workspace status output (see step 5) reports what an already-created workspace was built against.

### Machine Output On stdout

Under `--format json`, **stdout carries exactly one JSON document and nothing else**.
All logging, progress, and warnings go to stderr, and a fatal error is the stderr error
envelope below with stdout left empty. Parse the whole of stdout — a host does not need
to scan for the first `{`, skip banner lines, or tolerate trailing output, and any
script that produced such output would be failing this contract rather than expressing
a variation of it.

Two properties an orchestrator should not mistake for violations:

- **A non-zero exit does not mean "no document".** Commands whose job is to assess a
  workspace — `doctor.py`, `lint.py`, `publication_readiness.py`,
  `smoke_validate_workspace.py`, `workspace_status.py`, `workspace_gc.py`,
  `fleet_status.py` — report an unreadable or failing workspace *as* their JSON
  document and exit non-zero. Read stdout first; the envelope appears only when no
  report could be built at all.
- **One documented stream exception.** `source_inventory.py --dry-run` *without*
  `--report` emits newline-delimited JSON manifest records (JSONL), one record per
  line, preserving its dry-run stream contract. See
  [source-manifest.md](source-manifest.md). Every other JSON surface is a single
  document. Note that a bare `--dry-run` also counts as machine mode for the error
  envelope.

`tests/test_json_stdout_purity.py` enforces this per command, and any script that
gains a `--format` option is required to enroll, so the guarantee cannot quietly
regress.

### Error Envelope

When a workspace script that supports machine output fails fatally under
`--format json`, `--format jsonl`, or a JSON-only dry run, it writes one error
object to stderr and exits non-zero:

```json
{
  "schema_version": "1.0",
  "error_code": "CONFIG_MISSING",
  "message": "Missing config: /workspace/research.yml",
  "recoverable": true,
  "remediation": "Run from an initialized workspace or pass --project-root to one."
}
```

Some scripts add a small `details` object for useful correlation context, such
as `question_claim.py` and `question_resolve.py` reporting `action`, `slug`,
and `agent_id`. Text mode continues to print human-readable stderr.

#### JSON Output Scripts

Every script documented here with JSON output must import the shared
`_script_errors` helper and use the shared envelope for fatal setup, validation,
or refusal errors. Commands that return a normal JSON report with a non-zero
verdict, such as failed smoke validation, still reserve the envelope for fatal
errors that prevent the report from being built.

| Script | JSON mode | Fatal envelope codes |
|--------|-----------|----------------------|
| `evidence_snapshots.py` | `python3 scripts/evidence_snapshots.py prepare\|export\|check\|verify --format json` with a JSON request on stdin and explicit trust for offline verification | `EVIDENCE_SNAPSHOT_REFUSED` |
| `evidence_assessments.py` | `python3 scripts/evidence_assessments.py prepare\|issue\|check\|plan-refresh\|apply-refresh --format json` with a bounded JSON request on stdin | `EVIDENCE_ASSESSMENT_REFUSED` |
| `evidence_temporal.py` | `python3 scripts/evidence_temporal.py evaluate --format json` with a bounded JSON request on stdin | `EVIDENCE_TEMPORAL_REFUSED` |
| `evidence_usage.py` | `python3 scripts/evidence_usage.py transact\|status\|check\|lineage\|materialize --format json` | `EVIDENCE_USAGE_REFUSED` |
| `qualified_packet.py` | `python3 scripts/qualified_packet.py profiles\|packet\|execution --format json` | `SOURCE_UNKNOWN`, `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_MISSING`, `MANIFEST_INVALID` |
| `coverage_manifest.py` | `python3 scripts/coverage_manifest.py init\|show\|validate\|set-facet\|evaluate --format json` | `DEPENDENCY_MISSING`, `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `COVERAGE_MANIFEST_INVALID`, `COVERAGE_MANIFEST_EXISTS`, `COVERAGE_CLAIM_PROBE_INVALID`, `COVERAGE_FACET_UNKNOWN`, `COVERAGE_POLICY_UNKNOWN`, `COVERAGE_TEMPLATE_INVALID`, `SOURCE_UNKNOWN`, `REQUEST_UNKNOWN`, `REQUEST_NOT_LINKED`, `FACET_SCOPE_CONFLICT`, `VALUE_INVALID`, `SLUG_INVALID`, `SLUG_UNKNOWN`, `WORKSPACE_UNREADABLE`, `COVERAGE_INPUTS_CHANGED`, `COVERAGE_WRITE_UNCERTAIN`, `WORKSPACE_PATH_REFUSED` |
| `discover_sources.py` | `python3 scripts/discover_sources.py --format json <command>` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `VALUE_INVALID`, `DISCOVERY_DISABLED`, `DISCOVERY_PROVIDER_DISABLED`, `NOT_IMPLEMENTED`, `DISCOVERY_NETWORK_ERROR`, `DISCOVERY_RESPONSE_INVALID`, `ARXIV_RATE_LIMITED`, `OPENALEX_AUTH_REQUIRED`, `OPENALEX_RATE_LIMITED`, `SEARCH_PROVIDER_DISABLED`, `SEARCH_PROVIDER_FAILED`, `GITHUB_AUTH_REQUIRED`, `GITHUB_RATE_LIMITED`, `CANDIDATE_UNKNOWN`, `REQUEST_UNKNOWN`, `REQUEST_NOT_OPEN`, `QUESTION_UNKNOWN`, `DISCOVERY_RUN_STATE_INVALID`, `DISCOVERY_RUN_RECOVERY_REQUIRED`, `DISCOVERY_RUN_ID_INVALID`, `DISCOVERY_RUN_UNKNOWN`, `DISCOVERY_RUN_TERMINAL`, `DISCOVERY_RUN_ID_REQUIRED`, `ACADEMIC_PROVIDER_REQUEST_LEDGER_INVALID`, `ACADEMIC_PROVIDER_REQUEST_BUDGET_EXCEEDED`, `ACADEMIC_PROVIDER_REQUEST_LEDGER_WRITE_FAILED`, `PROVIDER_NOT_REGISTERED`, `PROVIDER_REGISTRATION_INVALID`, `PROVIDER_REQUEST_INVALID`, `PROVIDER_PLAN_INVALID`, `ACQUISITION_DOMAIN_NOT_DECLARED`, `ACQUISITION_PROVIDER_RATE_LIMITED`, `WORKSPACE_UNREADABLE` |
| `doctor.py` | `python3 scripts/doctor.py --format json` | `WORKSPACE_UNREADABLE` for fatal setup exceptions; missing capabilities are normal report checks. Registered-provider problems are report findings carrying `PROVIDER_NOT_REGISTERED` (authorized but not installed) and `PROVIDER_REGISTRATION_INVALID` (installed but refused), never fatal envelopes. |
| `export_answers.py` | `python3 scripts/export_answers.py --format json` or `--format jsonl` | `DEPENDENCY_MISSING`, `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `HANDOFF_SIGNATURE_INVALID`, `WORKSPACE_UNREADABLE` |
| `fetch_sources.py` | `python3 scripts/fetch_sources.py --format json <provider> <command>`, or `python3 scripts/fetch_sources.py --format json registered get --id ID --request-file PATH` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `ACQUISITION_DISABLED`, `ACQUISITION_PROVIDER_DISABLED`, `ACQUISITION_LIMIT_EXCEEDED`, `ARXIV_ID_INVALID`, `ACQUISITION_NETWORK_ERROR`, `ACQUISITION_RESPONSE_INVALID`, `ACQUISITION_ARCHIVE_UNSAFE`, `ACQUISITION_TARGET_EXISTS`, `PROVIDER_NOT_REGISTERED`, `PROVIDER_REGISTRATION_INVALID`, `PROVIDER_REQUEST_INVALID`, `PROVIDER_PLAN_INVALID`, `ACQUISITION_DOMAIN_NOT_DECLARED`, `ACQUISITION_PROVIDER_RATE_LIMITED`, `OPENALEX_ID_INVALID`, `OPENALEX_RESOLUTION_UNCERTAIN`, `OPENALEX_AUTH_REQUIRED`, `OPENALEX_RATE_LIMITED`, `OPENALEX_PDF_UNAVAILABLE`, `GITHUB_AUTH_REQUIRED`, `GITHUB_RATE_LIMITED`, `OPENALEX_RESOLUTION_AMBIGUOUS`, `GITHUB_REPO_INVALID`, `GITHUB_NOT_FOUND`, `GITHUB_RELEASE_UNAVAILABLE`, `GITHUB_ARCHIVE_TOO_LARGE`, `GITHUB_ARCHIVE_BUDGET_EXCEEDED`, `ACQUISITION_DOMAIN_NOT_ALLOWED`, `ACQUISITION_ARCHIVE_LIMIT_EXCEEDED`, `ACQUISITION_PATH_UNSAFE`, `ACQUISITION_RECOVERY_REQUIRED`, `ACQUISITION_RECOVERY_FAILED`, `ACQUISITION_MARKER_INVALID`, `ACQUISITION_COMMIT_INCOMPLETE`, `ACQUISITION_WRITE_FAILED`, `ACQUISITION_METADATA_MISSING`, `ACQUISITION_METADATA_UNREADABLE`, `ACQUISITION_METADATA_INVALID`, `ACQUISITION_DATE_METADATA_INVALID`, `ACQUISITION_RUN_ID_REQUIRED`, `ACQUISITION_RUN_ID_INVALID`, `ACQUISITION_RUN_UNKNOWN`, `ACQUISITION_RUN_TERMINAL`, `ACQUISITION_RUN_STATE_INVALID`, `ACQUISITION_RUN_RECOVERY_REQUIRED`, `SOURCE_NOT_FOUND`, `SIDECAR_MISSING`, `SIDECAR_INVALID`, `NOT_IMPLEMENTED` |
| `intake_questions.py` | `python3 scripts/intake_questions.py --format json`, or any `--dry-run` | `DEPENDENCY_MISSING`, `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `HANDOFF_SIGNATURE_INVALID`, `INTAKE_FIELD_TOO_LONG`, `INTAKE_TOTAL_CAP_EXCEEDED`, `INTAKE_RATE_LIMITED`, `WORKSPACE_UNREADABLE` |
| `lint.py` | `python3 scripts/lint.py --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `WORKSPACE_UNREADABLE` |
| `normalize_sources.py` | `python3 scripts/normalize_sources.py --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_MISSING`, `MANIFEST_INVALID`, `SOURCE_UNKNOWN`, `SOURCE_NOT_NORMALIZABLE`, `NORMALIZATION_PROFILE_UNSUPPORTED`, `WORKSPACE_UNREADABLE`, `SOURCE_BOUNDED_EXECUTION_UNSUPPORTED`, `SOURCE_EXTRACTION_FAILED`, `SOURCE_INPUT_LIMIT`, `SOURCE_NORMALIZATION_LIMIT`, `SOURCE_NORMALIZATION_REQUEST_INVALID`, `SOURCE_SCOPE_INVALID`, `OPERATION_CONTROL_INVALID`, `OPERATION_CLOCK_REGRESSION`, `OPERATION_DEADLINE_EXCEEDED`, `OPERATION_CANCEL_UNKNOWN`, `OPERATION_CANCELLED`, `OPERATION_PROCESS_BOUNDARY_UNSUPPORTED` |
| `normalize_verify.py` | `python3 scripts/normalize_verify.py --format json`, optionally with repeated `--source-id ID` | `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_INVALID`, `SOURCE_UNKNOWN`, `TOOLING_MISSING`, `WORKSPACE_UNREADABLE` |
| `orchestration_controller.py` | `python3 scripts/orchestration_controller.py start\|next\|submit\|status --format json` | `CONFIG_MISSING`, `CONFIG_INVALID`, `ORCHESTRATION_ID_INVALID`, `ACTION_ID_INVALID`, `AGENT_ID_INVALID`, `ORCHESTRATION_EXISTS`, `ORCHESTRATION_UNKNOWN`, `ORCHESTRATION_STATE_INVALID`, `ORCHESTRATION_EVENTS_INVALID`, `ORCHESTRATION_OWNER_MISMATCH`, `ORCHESTRATION_DRIVER_BUSY`, `ORCHESTRATION_UPGRADE_IN_PROGRESS`, `ORCHESTRATION_WRITE_FAILED`, `ORCHESTRATION_WORKSPACE_UNSAFE`, `ORCHESTRATION_WORKSPACE_HEALTH_CHANGED`, `ORCHESTRATION_PROVIDER_POLICY_CHANGED`, `ORCHESTRATION_DELEGATION_CHANGED`, `ORCHESTRATION_CONTROL_REPAIR_REQUIRED`, `ORCHESTRATION_TRUSTED_INPUT_UNSAFE`, `ORCHESTRATION_TRUSTED_INPUT_CHANGED`, `ORCHESTRATION_LEGACY_ACTION_UNBOUND`, `ACTION_NOT_PENDING`, `RESULT_UNREADABLE`, `RESULT_INVALID`, `RESULT_CONFLICT`, `ORCHESTRATION_POSTCONDITION_FAILED`, `ORCHESTRATION_STATE_UNREADABLE`, `ORCHESTRATION_SCOPE_EXCEEDED`, `WORK_ORDER_INVALID`, `CANDIDATE_STORE_INVALID`, `SOURCE_REQUESTS_INVALID`, `WORKSPACE_UNREADABLE` |
| `query_index.py` | `python3 scripts/query_index.py QUERY --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_MISSING`, `MANIFEST_INVALID`, `QUERY_MISSING`, `WORKSPACE_UNREADABLE` |
| `question_claim.py` | `python3 scripts/question_claim.py claim --slug SLUG --agent-id AGENT --format json` | `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `CLAIM_HELD`, `CLAIM_NOT_STALE`, `STEAL_THRESHOLD_REQUIRED`, `STEAL_FLAG_REQUIRED`, `STEAL_NOT_APPLICABLE`, `STATUS_NOT_CLAIMABLE`, `STATUS_NOT_RELEASABLE`, `SLUG_INVALID`, `SLUG_UNKNOWN`, `PAGE_INVALID`, `AGENT_ID_INVALID` |
| `question_resolve.py` | `python3 scripts/question_resolve.py answer\|block\|defer\|reject\|reopen --slug SLUG --agent-id AGENT ... --format json` | `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `CLAIM_HELD`, `STATUS_NOT_RESOLVABLE`, `STATUS_NOT_REOPENABLE`, `SOURCE_NOT_NORMALIZED`, `QUESTION_NOT_CLAIMED`, `ANSWER_SOURCE_REQUIRED`, `COVERAGE_REQUIRED`, `COVERAGE_BLOCKED`, `COVERAGE_SOURCE_NOT_ACCEPTED`, `COVERAGE_MANIFEST_INVALID`, `ANSWER_PAGE_INVALID`, `ANSWER_PAGE_MISSING`, `SOURCE_UNKNOWN`, `REQUEST_UNKNOWN`, `REQUEST_NOT_LINKED`, `REQUEST_SCOPE_MISMATCH`, `QUESTION_REOPEN_DELEGATED`, `ORCHESTRATION_STATE_UNREADABLE`, `RESOLUTION_REASON_INVALID`, `VALUE_INVALID`, `PAGE_INVALID`, `AGENT_ID_INVALID` |
| `question_status.py` | `python3 scripts/question_status.py --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `WORKSPACE_UNREADABLE` |
| `publication_readiness.py` | `python3 scripts/publication_readiness.py --format json` or `python3 scripts/publication_readiness.py --format json bundle --run-id RUN_ID` | `CONFIG_MISSING`, `CONFIG_INVALID`, `RUN_ID_INVALID`, `WORKSPACE_UNREADABLE` |
| `run_controller.py` | `python3 scripts/run_controller.py start\|transition\|status\|event\|heartbeat\|adopt\|abandon\|recover\|override-manual-url-budget\|finish --format json` | `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `RUN_ID_REQUIRED`, `RUN_ID_INVALID`, `RUN_EXISTS`, `RUN_UNKNOWN`, `RUN_STATE_INVALID`, `RUN_TRANSITION_INVALID`, `RUN_TERMINAL`, `RUN_ACADEMIC_PROVIDER_ACCOUNTING_EXISTS`, `RUN_MUTATION_RECOVERY_REQUIRED`, `RUN_MUTATION_WRITE_FAILED`, `RUN_PENDING_EVENT_INVALID`, `RUN_EVENTS_INVALID`, `RUN_EVENT_ID_CONFLICT`, `RUN_ADOPT_THRESHOLD_REQUIRED`, `RUN_ABANDON_THRESHOLD_REQUIRED`, `RUN_NOT_STALE`, `BUDGET_EXCEEDED`, `BUDGET_OVERRIDE_INVALID`, `RUN_COMPLETION_NOT_READY`, `RUN_COMPLETION_READINESS_INVALID`, `RUN_COMPLETION_READINESS_UNREADABLE`, `FINAL_VERDICT_REQUIRED`, `EVENT_TYPE_INVALID`, `EVENT_DATA_INVALID`, `VALUE_INVALID`, `AGENT_ID_INVALID`, `WORKSPACE_UNREADABLE`, `RUN_JOB_RESERVATION_INVALID`, `RUN_JOB_RESERVATION_PENDING`, `RUN_JOURNAL_CHANGED`, `RUN_JOURNAL_LIMIT`, `RUN_JOURNAL_UNREADABLE`, `RUN_JOURNAL_UNSAFE`, `RUN_JOURNAL_UNSUPPORTED` |
| `run_report.py` | `python3 scripts/run_report.py baseline --output PATH --format json`, `python3 scripts/run_report.py --baseline PATH --format json`, or `python3 scripts/run_report.py --run-id RUN_ID --format json` | `DEPENDENCY_MISSING`, `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `BASELINE_MISSING`, `BASELINE_INVALID`, `RUN_ID_REQUIRED`, `RUN_ID_INVALID`, `RUN_UNKNOWN`, `RUN_STATE_INVALID`, `WORKSPACE_UNREADABLE` |
| `smoke_validate_workspace.py` | `python3 scripts/smoke_validate_workspace.py --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `WORKSPACE_UNREADABLE` for fatal setup exceptions. A provider id no registration supplies is a HIGH report finding carrying `PROVIDER_NOT_REGISTERED`, not a fatal envelope — it fails the smoke verdict, which is what reaches `ORCHESTRATION_WORKSPACE_UNSAFE`. |
| `source_inventory.py` | `python3 scripts/source_inventory.py --report --format json`, or `--dry-run --format json` JSONL records | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_INVALID`, `INVENTORY_CHECKSUM_REQUIRED`, `INVENTORY_CHECKSUM_MISMATCH`, `WORKSPACE_UNREADABLE`, `INVENTORY_LIMIT`, `INVENTORY_REQUEST_INVALID`, `INVENTORY_SCOPE_INVALID`, `SOURCE_INPUT_LIMIT`, `WORKSPACE_PATH_REFUSED` |
| `source_requests.py` | `python3 scripts/source_requests.py list --format json`, `python3 scripts/source_requests.py fulfill --request-id ID --source-id ID --format json`, or `python3 scripts/source_requests.py plan-fetch --request-id ID --format json` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `MANIFEST_INVALID`, `QUESTION_UNKNOWN`, `REQUEST_UNKNOWN`, `REQUEST_KIND_INVALID`, `REQUEST_KIND_UNDECLARED`, `REQUEST_SCOPE_INVALID`, `REQUEST_SCOPE_MISMATCH`, `REQUEST_SCOPE_MISSING`, `REQUEST_ALREADY_FULFILLED`, `SOURCE_UNKNOWN`, `COVERAGE_MANIFEST_INVALID`, `SOURCE_REQUEST_FULFILL_DELEGATED`, `ORCHESTRATION_STATE_UNREADABLE`, `WORKSPACE_UNREADABLE`, `WORKSPACE_PATH_REFUSED` |
| `verify_citations.py` | `python3 scripts/verify_citations.py --format json`, optionally `--live --provider arxiv\|openalex` | `DEPENDENCY_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `VALUE_INVALID`, `ACQUISITION_DISABLED`, `ACQUISITION_PROVIDER_DISABLED`, `ACQUISITION_NETWORK_ERROR`, `ACQUISITION_RESPONSE_INVALID`, `WORKSPACE_UNREADABLE` |
| `verify_quotes.py` | `python3 scripts/verify_quotes.py --slug SLUG --format json`, optionally with `--write --verified-by AGENT` | `CONFIG_MISSING`, `CONFIG_INVALID`, `SLUG_INVALID`, `QUESTION_UNKNOWN`, `PAGE_INVALID`, `GROUNDING_INVALID`, `GROUNDING_VERIFIER_REQUIRED`, `GROUNDING_QUOTE_INVALID`, `GROUNDING_ANCHOR_INVALID`, `TOOLING_MISSING`, `WORKSPACE_UNREADABLE` |
| `check_retractions.py` | `python3 scripts/check_retractions.py --format json`, optionally `--live` and `--source-id ID` | `CONFIG_INVALID`, `RETRACTION_LOOKUP_DISABLED`, `RETRACTION_STORE_INVALID`, `SOURCE_NOT_FOUND`, `LOCK_UNAVAILABLE`, `WORKSPACE_UNREADABLE` |
| `find_contradictions.py` | `python3 scripts/find_contradictions.py pairs\|request --format json`, or `python3 scripts/find_contradictions.py check --answers FILE --format json` | `CONFIG_MISSING`, `CONFIG_INVALID`, `VALUE_INVALID`, `SLUG_INVALID`, `QUESTION_UNKNOWN`, `WORKSPACE_UNREADABLE` |
| `propose_searches.py` | `python3 scripts/propose_searches.py propose\|list\|approve\|reject\|run --format json` | `CONFIG_MISSING`, `CONFIG_INVALID`, `VALUE_INVALID`, `QUESTION_UNKNOWN`, `REVIEWER_INVALID`, `SEARCH_PROPOSAL_UNKNOWN`, `SEARCH_HAS_NO_SERVICE`, `SEARCH_ALREADY_DECIDED`, `SEARCH_NOT_APPROVED`, `SEARCH_SERVICE_CHANGED`, `SEARCH_REQUEST_DIFFERS`, `SEARCH_SESSION_ACTIVE`, `SEARCH_STORE_INVALID`, `SEARCH_STORE_NOT_WRITTEN`, `ORCHESTRATION_STATE_UNREADABLE`, `LOCK_UNAVAILABLE`, `WORKSPACE_PATH_REFUSED`, `WORKSPACE_UNREADABLE`, and for `run` those of `discover_sources.py` |
| `workspace_status.py` | `python3 scripts/workspace_status.py --format json`, `--check-complete --format json`, or `--run-id RUN_ID --format json` | `DEPENDENCY_MISSING`, `TOOLING_MISSING`, `CONFIG_MISSING`, `CONFIG_INVALID`, `RUN_ID_INVALID`, `RUN_UNKNOWN`, `RUN_STATE_INVALID`, `WORKSPACE_UNREADABLE` |

Managed runner host failures occur before the workspace controller can accept a
result:

| Code | Meaning | Typical remediation |
|------|---------|---------------------|
| `RUNNER_ISOLATION_UNAVAILABLE` | The selected runner/runtime or platform cannot enforce the required permission profile. | For Codex, install CLI 0.138+ outside the writable workspace and reinstall it if the npm/pnpm/bun platform runtime is missing; EvidenceWiki grants only that native runtime tree read-only. For Claude, install `bubblewrap` and `socat` on Linux/WSL2 or use the built-in `sandbox-exec` and `touch` on macOS. No worker or parent session was started by preflight. |
| `RUNNER_DELEGATED_ACQUISITION_UNSUPPORTED` | The workspace declares `orchestration.acquisition: delegated`, so acquisition work orders are addressed to an external acquirer no managed worker can be. | Drive this workspace with `orchestrate start/next/submit`, which is the mode delegation is designed for, or remove the declaration to acquire through workspace providers. Refused before the runner is resolved and before `run` creates a session, so nothing was started. |
| `CONTROL_ARTIFACT_UNSAFE` | The host cannot construct the bounded snapshot of tripwire-protected controls because a tripwire root is too large or contains a link or special file. | Inspect the named workspace-relative path, restore a bounded regular-file tree, and resume the same action. Preventive-only read-only roots are sandbox controls, not recursively hashed tripwire roots. |
| `CONTROL_ARTIFACT_TAMPERED` | A worker changed tripwire-protected path membership, file type, mode, or content. Timestamp-only drift is not included. | Inspect the exact workspace-relative changes and any quarantined valid result. No result was submitted and no file was automatically restored or rolled back. Restore the issued control state, then resume with `--acknowledge-control-repair`; the controller still checks its trusted-input fingerprint. Start a new session for intentional static-control changes. |
| `CONTROL_REPAIR_REQUIRED` | A prior host attempt detected control drift and managed resume is paused before any controller or worker command. | Inspect the retained attempt and any quarantine, restore the issued state, then rerun `orchestrate resume --acknowledge-control-repair`. The flag acknowledges inspection; it does not accept quarantine or bypass fingerprints. |
| `CONTROL_REPAIR_MISMATCH` | The tripwire-protected controls do not match `expected_control_fingerprint` in `runs/orchestration-guards/<orchestration_id>.json`. | Restore the reported control files exactly and retry acknowledgement, or start a new session for an intentional change. No acknowledgement was recorded. |
| `CONTROL_REPAIR_BASELINE_MISSING` | A retained `control_tampered` attempt has no durable pre-action guard fingerprint, so repair cannot be verified. | Preserve the affected session for inspection and start a new orchestration session from reviewed workspace state. Do not fabricate or infer a baseline. |
| `ORCHESTRATION_LEASE_INVALID` | The pending work order's absolute lease expiry is malformed. | Inspect or restore the controller-owned work order, then resume the same action. No worker was launched. |
| `ORCHESTRATION_LEASE_EXPIRED` | The pending work-order lease expired before a fresh worker could launch. | Resume the session so the controller renews the lease attempt for the same action ID. |
| `ORCHESTRATION_LEASE_ACTIVE` | A retained `running` host attempt may still own the same current lease attempt. | Wait for the absolute lease expiry, then resume so the controller can renew that same action. Do not launch an overlapping worker. |
| `ORCHESTRATION_ALREADY_RUNNING` | Another package-managed host holds the session-scoped managed-host window lock for its whole run or resume. | Wait for that host to finish or stop it before resuming. Do not run an external protocol driver concurrently; no worker was launched by the refused host. Distinct from the controller's `ORCHESTRATION_DRIVER_BUSY`, which refuses a single contended invocation. |

Stable error codes:

| Code | Meaning | Typical remediation |
|------|---------|---------------------|
| `COVERAGE_INPUTS_CHANGED` | Coverage control inputs or the retained plan no longer match the request. | Use the serialized coverage operation; recapture current inputs and prepare a fresh plan under its native lock. |
| `COVERAGE_WRITE_UNCERTAIN` | A coverage write did not return a complete result; its commit outcome is unknown. | Inspect and reconcile the manifest desired state before another write; retain uncertain artifacts. |
| `DRAFT_ADMISSION_INVALID` | The proposal does not satisfy the bounded closed draft contract. | Use the current closed proposal contract and exact original/source bindings; retain unaccepted drafts. |
| `DRAFT_ADMISSION_REFUSED` | Current request, source, inventory or publication bindings prevent draft admission. | Retain the last valid inventory and supply current exact original/source scope through serialized admission. |
| `DRAFT_ADMISSION_UNSUPPORTED` | The proposal requires an unsupported original/source mapping. | Select a supported original/source mapping in a new frozen run; preserve the existing inventory. |
| `INVENTORY_LIMIT` | Source inventory exceeds its selected finite record cap. | Select a smaller configured raw scope or explicitly increase the permitted finite record cap. |
| `INVENTORY_REQUEST_INVALID` | Inventory arguments are malformed or lack supported finite bounds. | Supply correctly typed inventory arguments and supported finite positive bounds. |
| `INVENTORY_SCOPE_INVALID` | Configured inventory, lock or activity paths leave the selected workspace. | Keep configured inventory, lock and activity-log paths inside the selected workspace. |
| `LOCK_UNAVAILABLE` | A workspace lock is held or cannot be taken. | Retry after the other command has ended. |
| `RETRACTION_LOOKUP_DISABLED` | `check_retractions.py --live` without both switches of `integrations.retractions`. | A person turns them on, or the command runs without `--live`. |
| `RETRACTION_STORE_INVALID` | `sources/retractions.jsonl` cannot be read whole, or would grow past what is read. Nothing is written. | Repair the file or restore it from a copy, then look up again. |
| `REVIEW_NOTICES_MISMATCH` | A retraction was to be accepted without the current notices id. | Read the notices in the refusal and pass `--notices` with their ids. |
| `OPERATION_CANCELLED` | The host observed a cancellation request at the native control boundary. | Preserve and reconcile earlier effects; cancellation does not establish rollback. |
| `OPERATION_CANCEL_UNKNOWN` | A cancellation probe could not establish a reliable result within its finite wait. | Preserve uncertain cancellation and effects; reconcile within finite bounds without assuming execution stopped. |
| `OPERATION_CLOCK_REGRESSION` | The host UTC clock moved backwards during a bounded operation. | Restore a reliable host clock and reconcile against original stored deadlines; grant no fresh time. |
| `OPERATION_CONTROL_INVALID` | The host operation control has an invalid configuration or object identity. | Supply a current trusted host control with a finite timeout and an explicit UTC deadline. |
| `OPERATION_DEADLINE_EXCEEDED` | The original UTC deadline or monotonic allowance expired. | Stop expired work and use separately bounded cleanup; do not renew the work deadline. |
| `OPERATION_PROCESS_BOUNDARY_UNSUPPORTED` | The host cannot enforce the required native process-group execution boundary. | Select an enforceable native process boundary; do not use an unbounded fallback. |
| `RUN_JOB_RESERVATION_INVALID` | A job reservation exceeds frozen run permissions, budgets or its original lease. | Reserve permitted work within frozen grants, budgets and the original deadline; do not renew its lease or policy. |
| `RUN_JOB_RESERVATION_PENDING` | A retained job still occupies the run reservation. | Reconcile the retained job and keep uncertain usage reserved before considering further work. |
| `RUN_JOURNAL_CHANGED` | Canonical run bytes or their native path identity changed during capture or publication. | Recapture stable canonical bytes and reconcile the existing request before retrying. |
| `RUN_JOURNAL_LIMIT` | Canonical run data exceeds a supported byte, event or structural bound. | Preserve retained history and select a supported bounded run; do not truncate history to satisfy a cap. |
| `RUN_JOURNAL_UNREADABLE` | Required canonical run bytes are missing or cannot be captured safely. | Restore readable canonical files from verified retained state; preserve history and reject worker-provided reconstruction. |
| `RUN_JOURNAL_UNSAFE` | Canonical journal paths or files violate native custody requirements. | Use ordinary, unaliased canonical files and safe native parent paths. |
| `RUN_JOURNAL_UNSUPPORTED` | The host lacks native anchored descriptor operations required for journal custody. | Select a host supporting native anchored descriptor operations; do not bypass custody checks. |
| `SOURCE_BOUNDED_EXECUTION_UNSUPPORTED` | The selected extractor cannot enforce the supplied execution or snapshot bounds. | Use supported native bounded normalization or a separately qualified bounded host executor. |
| `SOURCE_EXTRACTION_FAILED` | A bounded native extractor failed to return a valid result. | Retain prior artifacts and diagnostics; correct the supported extraction condition within explicit bounds. |
| `SOURCE_INPUT_LIMIT` | Local source capture exceeds a declared entry or byte bound. | Select smaller authorized inputs or a permitted finite allowance before a new operation. |
| `SOURCE_NORMALIZATION_LIMIT` | Normalization selection or extraction payload exceeds a supported finite bound. | Select fewer supported sources or smaller payloads within finite normalization bounds. |
| `SOURCE_NORMALIZATION_REQUEST_INVALID` | Normalization selectors, argument types or bounds are invalid. | Supply the closed normalization request with valid selectors, booleans and supported finite bounds. |
| `SOURCE_SCOPE_INVALID` | Source or generated paths violate the selected normalization workspace scope. | Keep source and generated paths in the workspace, preserve direct-original mappings, and avoid input/output overlap. |
| `WORKSPACE_PATH_REFUSED` | A path is outside the workspace or has an unsupported native identity or file kind. | Select ordinary, unaliased in-scope paths on a supported native platform; preserve existing artifacts. |
| `EVIDENCE_REVISION_CHANGED` | Workspace content or the publication implementation changed during capture or evaluation, or differs from the expected revision. | Retry with the current revision after active writers finish. |
| `EVIDENCE_REVISION_INVALID` | The expected revision is not a canonical SHA-256 identity. | Supply the revision identifier returned by a successful capture. |
| `EVIDENCE_REVISION_LIMIT` | Capture exceeds the file, byte, entry, nesting, or retry bound. | Reduce the captured workspace or use the documented retry limit. |
| `EVIDENCE_REVISION_UNSAFE` | A capture path is linked, nonportable, nonregular, or cannot be read safely. | Restore ordinary local files and safe paths before recapturing. |
| `EVIDENCE_REVISION_UNSUPPORTED` | The platform cannot provide the required anchored, no-follow file reads. | Capture on a platform supporting the required filesystem operations. |
| `EVIDENCE_SNAPSHOT_REFUSED` | Snapshot selection, authorization, registration, content, or offline verification failed; `details.reason` identifies the boundary. | Check the declared selection, independent authority and host registration; preserve rejected bytes for inspection. |
| `EVIDENCE_TEMPORAL_REFUSED` | The temporal request, immutable clocks, checkpoint, or authority failed validation; `details.reason` identifies the boundary. | Correct the bounded request or supply valid immutable evidence and independent authority. |
| `EVIDENCE_ASSESSMENT_REFUSED` | Assessment preparation, attestation, current eligibility or refresh failed validation; `details.reason` identifies the boundary. | Check the bounded request, current source revisions, assessment authority and host checkpoint. |
| `EVIDENCE_USAGE_REFUSED` | The host rejected a revision, usage event, rights check, lineage query, or materialization; `details.reason` identifies the boundary. | Provide current authorization for the exact sanitized revision and requested use. |
| `PUBLICATION_CONFIG_INVALID` | Selected publication configuration is malformed, excessively nested, or names an unsafe local path. | Correct the configuration and use workspace-relative paths. |
| `PUBLICATION_OUTPUT_INVALID` | Selected publication output would be written inside the workspace being evaluated. | Choose an output destination outside that workspace. |
| `PUBLICATION_QUESTION_UNKNOWN` | A selected question slug does not exist in the captured workspace. | Choose existing question slugs from the current workspace. |
| `PUBLICATION_SAFETY_REFUSED` | Retained content matches the publication secret guard. | Remove or sanitize the reported sensitive content before evaluating again. |
| `PUBLICATION_SELECTION_INVALID` | Question selection is empty, oversized, or contains an invalid slug. | Supply one to 1000 portable question slugs. |
| `QUESTION_BLOCKERS_UNFULFILLED` | Reopening a question found unfulfilled or untrusted blocking requests. | Fulfil every blocker with normalized evidence through its owning acquisition flow, retaining request and claim audit records. |
| `DEPENDENCY_MISSING` | Required runtime dependency is unavailable. | Install the dependency and rerun. |
| `PLATFORM_UNSUPPORTED` | The command runs on native Windows, which EvidenceWiki does not support. The refusal happens on import, before any workspace effect. | Run EvidenceWiki on Linux or macOS; on Windows, use a Linux environment such as WSL2. |
| `CONFIG_MISSING` | `research.yml` is missing. | Run from an initialized workspace or pass `--project-root`. |
| `CONFIG_INVALID` | `research.yml` or contract metadata is malformed. | Fix the workspace config. |
| `WORKSPACE_UNREADABLE` | Required workspace state could not be read. | Check the path and starter files. |
| `PACKET_VALIDATOR_UNAVAILABLE` | A qualified context packet could not be validated because the pinned `llm-wiki-engine` validator is not usable in the interpreter that runs the scripts. `details.reason` is `packet_validator_missing`, `packet_validator_version_mismatch` or `packet_validator_code_mismatch`; the message names the cause. This is a refusal of the environment, not a property of the packet, and nothing is recorded about the packet. | Follow the remedy the refusal names, such as reinstalling the pinned version as ordinary files, making its files readable or restarting the process, then rerun. |
| `UPGRADE_WRITE_FAILED` | `evidence-wiki upgrade` could not atomically write starter-managed content. | Restore workspace write access and free space, preview with `--dry-run`, then retry. |
| `UPGRADE_PENDING_ORDER` | `evidence-wiki upgrade` (write mode or `--dry-run`) found an orchestration session holding a pending work order, an active driver on a session lock, or an unreadable `session.json`. `details.sessions[]` names each session with its `reason` (`pending_order`, `driver_active`, `session_unreadable`), the pending `action_id`, phase, and the request ids the order scopes when its work order is readable. Nothing was replaced. | Complete or fail the pending order through the driver, or preserve the session for audit and start a fresh one after upgrading; then retry once no driver is active. Dry run reads sessions without locking; write mode holds every session lock for the whole upgrade. |
| `UPGRADE_RETIRED_SCRIPT_CONFLICT` | `evidence-wiki upgrade` (write mode or `--dry-run`) found a script the starter no longer ships that it cannot remove safely. `details.paths[]` names each path with its `reason` (`modified`, `symlink`, `directory`, `hard_link`, `not_regular_file`, or `changed` when it changed during the upgrade). Nothing was written, except that a `changed` file is found only after managed writes. | Move each named path out of `scripts/`, keeping a copy if you need its contents, preview with `--dry-run`, then retry. |
| `MANIFEST_MISSING` | `sources/manifest.jsonl` is missing. | Run `scripts/source_inventory.py --report`. |
| `MANIFEST_INVALID` | Manifest JSONL is malformed. | Fix or regenerate the manifest. |
| `INVENTORY_CHECKSUM_REQUIRED` | Strict inventory mode refused one or more records without verified checksums. | Add provenance sidecars with verified `sha256:` checksums or rerun without `--require-checksum`. |
| `INVENTORY_CHECKSUM_MISMATCH` | Strict inventory mode refused one or more records with unverified checksum provenance. | Replace the delivered source or checksum after review, or rerun without `--reject-mismatch`. |
| `BASELINE_MISSING` | Run-report baseline is missing. | Capture `scripts/run_report.py baseline --output PATH` first. |
| `BASELINE_INVALID` | Run-report baseline has the wrong shape. | Use a run-report baseline artifact or unmodified question-status JSON document. |
| `RUN_ID_REQUIRED` | A run-controller command that needs an existing run omitted `--run-id`. | Pass `--run-id`, or use `run_controller.py start` to create a new run. |
| `RUN_ID_INVALID` | A run id is empty, path-like, or invalid on Windows. | Use a plain filename-safe run id. |
| `RUN_EXISTS` | `start` would overwrite an existing run directory. | Choose a different run id or inspect the existing run. |
| `RUN_UNKNOWN` | The requested run directory or snapshot does not exist. | List `runs/` and choose an existing run id. |
| `RUN_STATE_INVALID` | `runs/<run_id>/run-state.json` is malformed or has the wrong schema shape. | Repair or restore the run-state snapshot before continuing. |
| `RUN_TRANSITION_INVALID` | A requested state transition is not allowed by the run state machine. | Move only to an allowed next state, or use `finish` for terminal verdicts. |
| `RUN_TERMINAL` | A command attempted to mutate a terminal run. | Start a new run so the old terminal result remains auditable. |
| `BUDGET_EXCEEDED` | A runner-reported manual URL delivery or web download count for `transition` or `finish` is above the run's effective limit. | Record an approved override with `run_controller.py override-manual-url-budget --run-id RUN_ID --agent-id AGENT --new-limit N --override-reason TEXT --approved-by WHO`, then retry the same command. |
| `BUDGET_OVERRIDE_INVALID` | `override-manual-url-budget --new-limit` is not above the run's current manual URL delivery limit. | Rerun with a `--new-limit` greater than the limit the message reports; an override only raises that budget, never lowers it. |
| `RUN_ACADEMIC_PROVIDER_ACCOUNTING_EXISTS` | `start` found a retained non-empty or non-regular artifact where the run's empty academic-provider request ledger belongs. | Preserve the retained artifact for audit and start a new run under a fresh run id; do not truncate or replace provider accounting by hand. |
| `RUN_COMPLETION_NOT_READY` | `finish --final-verdict complete` re-evaluated publication readiness and the fresh verdict is not `ship`. | Resolve every returned `blocking_findings` entry and rerun `finish`, or close the run honestly with `--final-verdict no_ship` when that transition is legal. |
| `RUN_COMPLETION_READINESS_INVALID` | The publication-readiness evaluator returned a document with no string `verdict`, so `complete` cannot be verified. | Restore `scripts/publication_readiness.py` from the starter with `evidence-wiki upgrade`, then rerun `finish`. |
| `RUN_COMPLETION_READINESS_UNREADABLE` | Fresh publication readiness could not be evaluated at all during `finish --final-verdict complete`. | Reproduce the failure with `scripts/publication_readiness.py --format json`, fix the workspace state or dependency it names, then rerun `finish`. |
| `RUN_EVENTS_INVALID` | `runs/<run_id>/events.jsonl` has a malformed line, a record without a string `event_id`, or duplicate event ids. | Preserve the event log, restore a verified copy or repair the reported line or duplicate id, then run `run_controller.py recover --run-id RUN_ID --agent-id AGENT` before the next mutation. |
| `RUN_EVENT_ID_CONFLICT` | An event id already exists in the log with different content. | Preserve the event log and reconcile the two conflicting records by hand; a committed event is never rewritten, so no command resolves this for you. |
| `RUN_MUTATION_RECOVERY_REQUIRED` | The run has an interrupted state/event commit journaled as `_pending_event`. | Inspect `runs/<run_id>/run-state.json` and `events.jsonl`, then run `run_controller.py recover --run-id RUN_ID --agent-id AGENT` before attempting another mutation. |
| `RUN_MUTATION_WRITE_FAILED` | A run-state, event-log, ledger, or quarantine write failed at the reported boundary. | Restore write access or free space for the run directory, retain any generated `.tmp` artifact, then run `run_controller.py recover --run-id RUN_ID --agent-id AGENT` before retrying the mutation. |
| `RUN_PENDING_EVENT_INVALID` | `recover` found a `_pending_event` journal that is not an object with a string `event_id`. | Preserve `runs/<run_id>/run-state.json` for audit and restore a verified copy whose `_pending_event` has that shape before rerunning `run_controller.py recover --run-id RUN_ID --agent-id AGENT`. |
| `RUN_ADOPT_THRESHOLD_REQUIRED` | `adopt` omitted the stale-run threshold. | Pass `--if-stale-hours HOURS` after inspecting `runs/<run_id>/events.jsonl`. |
| `RUN_ABANDON_THRESHOLD_REQUIRED` | `abandon` omitted the stale-run threshold. | Pass `--if-stale-hours HOURS` after inspecting `runs/<run_id>/events.jsonl`. |
| `RUN_NOT_STALE` | `adopt` or `abandon` named a run whose liveness age is below `--if-stale-hours`. | Wait for the run to exceed the threshold or use a larger `--if-stale-hours` value; do not take a live run from its owner. |
| `EVENT_TYPE_INVALID` | `event --event-type` is not in the shared event vocabulary. | Use a documented run-controller event type, or a namespaced custom type such as `custom.operator.note`. |
| `ORCHESTRATION_ID_INVALID` | A parent orchestration id is empty, path-like, or over 160 characters, whether supplied on the command line or read back from a persisted work order. | Use a filename-safe orchestration id of at most 160 characters, or let `orchestrate start` generate one. If the refused id came from a persisted work order, restore that work order instead of starting a new session. |
| `ACTION_ID_INVALID` | An action id is empty, path-like, or over 160 characters, whether supplied to `submit --action-id`, read back from persisted session state, or derived by the controller for a child run. | Pass `submit --action-id` exactly the action id `next` returned. If the controller derived or read back the refused id, restore the retained work order, or start a fresh orchestration under a shorter orchestration id. |
| `ORCHESTRATION_EXISTS` | `start` would overwrite a retained parent session. | Resume or inspect that session, or start with another id. |
| `ORCHESTRATION_UNKNOWN` | The requested parent session does not exist. | Inspect `runs/orchestrations/` or start a session. |
| `ORCHESTRATION_STATE_INVALID` | A controller-owned artifact has an invalid schema or state: the parent session, a work order, the control-repair marker, or a trusted-input fingerprint. | Restore the controller-owned artifact the message names (session, work order, control-repair marker, or trusted-input fingerprint) from trusted recovery material. If no clean copy exists, preserve the session for audit and start a fresh orchestration. |
| `ORCHESTRATION_OWNER_MISMATCH` | A command supplied a different agent id from the session owner. | Retry with the owning `agent_id` or start a separately owned session. |
| `ORCHESTRATION_RETIRED` | A controller mutation names a permanently retired session. `recoverable: false`; status remains readable. | Preserve the session, archives, locks and retirement marker. Start a new orchestration for new work. |
| `ORCHESTRATION_RETENTION_UNSAFE` | Retirement or claim cleanup lacks valid terminal-state, ownership or archive proof, or cannot satisfy the requested payload policy. | Retain the evidence and resolve the reported state before retrying. Do not delete locks or retirement markers; archive retention cannot satisfy payload-erasure obligations. |
| `ORCHESTRATION_DRIVER_BUSY` | Another driver holds `runs/orchestrations/<orchestration_id>/.locks/session.lock` for the duration of its `start`, `next`, or `submit`. Exit code `6`, `recoverable: true`, and `details.holder` names the holder (`agent_id` or `null`, `pid`, `hostname`, `command`, `acquired_at`) when the advisory sidecar can be read. | Retry once the holder's call completes, or serialize drivers host-side; the refused call wrote nothing. Pass `--driver-wait-seconds SECONDS` to wait instead of refusing. `status` never needs this lock. Not `LOCK_UNAVAILABLE`, which still means no lock backend exists on this filesystem. |
| `ORCHESTRATION_UPGRADE_IN_PROGRESS` | `start`, `next`, `resume`, or `submit` took its session lock and then found `.locks/upgrade.lock` held: a workspace upgrade is replacing managed scripts and metadata. `recoverable: true`; the refused call wrote no session state. | Wait for the upgrade to finish, then retry the same command. The upgrade takes every session lock after its own, so a driver that already held its session refuses the upgrade instead. |
| `ORCHESTRATION_WORKSPACE_UNSAFE` | Workspace health, a HIGH validation finding, or a question-file integrity guard makes the next action unsafe. | Resolve the reported health or validation findings, then request the same next action again. If the message names a question file, first replace any link or special file under the questions directory with a stable singly linked regular file. |
| `ORCHESTRATION_PROVIDER_POLICY_CHANGED` | The retained session's explicit provider authority no longer matches `research.yml`. | Restore the reviewed provider policy or start a new parent session for the changed policy. |
| `ORCHESTRATION_DELEGATION_CHANGED` | The retained session's declared acquisition mode or acquirer no longer matches `research.yml` `orchestration:`. | Restore the declaration the session started under, or start a new parent session under the new one. |
| `SOURCE_REQUEST_FULFILL_DELEGATED` | Under `orchestration.acquisition: delegated`, `source_requests.py fulfill` or `record-attempt-failure` named a request that no live session's pending work order scopes. | Fulfil or record the attempt while executing the delegated acquisition work order that scopes the request, or finish the active session first. An identical re-fulfil (same request and source id) is a no-op and stays allowed. |
| `QUESTION_REOPEN_DELEGATED` | Under `orchestration.acquisition: delegated`, `question_resolve.py reopen` named a question that no live session's pending work order scopes. | Reopen the question while executing the work order that scopes it — any phase — or finish the active session first. |
| `ORCHESTRATION_STATE_UNREADABLE` | A workspace command could not read a session, a work order, or an action's order-claim ledger while deciding whether a mutation is scoped by a pending action or filing the claim that stands in for it, and the controller reports it for a ledger it cannot read while verifying a delegated acquisition submission. | Restore the orchestration control tree under `runs/`: sessions and work orders live in `runs/orchestrations/`, order claims in `runs/order-claims/<orchestration_id>/<action_id>.json`. Unreadable session state or order claims cannot authorize a mutation, so the command fails closed rather than permitting it. |
| `ORCHESTRATION_CONTROL_REPAIR_REQUIRED` | The workspace controller found a required `runs/orchestration-guards/<orchestration_id>.json` marker before `next` or `submit`. | Restore the issued state and use managed `orchestrate resume --acknowledge-control-repair`; direct protocol submission stays fail-closed until the marker is acknowledged. |
| `ACTION_NOT_PENDING` | `submit` named an action other than the persisted pending action. | Call `next` and submit the returned action id. |
| `RESULT_INVALID` | A work result violates the version 1.0 schema or safe-path rules. | Return exactly `schema_version`, `action_id`, `outcome`, a bounded `summary`, and an `artifacts` list of workspace-relative paths. |
| `RESULT_CONFLICT` | A completed action already retains a different result. | Treat the accepted result as immutable; do not overwrite it. |
| `ORCHESTRATION_POSTCONDITION_FAILED` | A worker reported completion but deterministic workspace artifacts do not satisfy the order, or a verification artifact or lifecycle audit could not be read safely. | Finish the same persisted action and resubmit it without changing the action id. If the message names an unreadable, unsafe, or changed workspace artifact, repair that artifact first; resubmission re-reads it. |
| `ORCHESTRATION_RESEARCH_BASELINE_UNAVAILABLE` | A pending legacy research action lacks its scoped question baseline. | Preserve the parent session for audit and start a fresh orchestration; do not infer the baseline after execution. |
| `ORCHESTRATION_DISCOVERY_BASELINE_UNAVAILABLE` | A pending legacy discovery action lacks its request-scoped candidate-state baseline. | Preserve the parent session for audit and start a fresh orchestration; do not infer created candidates after execution. |
| `ORCHESTRATION_CANDIDATE_REVIEW_BASELINE_UNAVAILABLE` | A pending legacy review action lacks its selected-candidate baseline. | Preserve the parent session for audit and start a fresh orchestration; do not infer prior selections. |
| `ORCHESTRATION_ACQUISITION_BASELINE_UNAVAILABLE` | A pending legacy acquisition action lacks its blocked-question or matching-evidence baseline. | Preserve the parent session for audit and start a fresh orchestration; do not infer question or source transitions. |
| `ORCHESTRATION_IMMUTABILITY_BASELINE_UNAVAILABLE` | A pending legacy discovery or review action lacks the exact raw/manifest no-fetch baseline. | Preserve the parent session for audit and start a fresh orchestration; never bind a baseline after worker execution. |
| `ORCHESTRATION_INTEGRITY_BASELINE_INVALID` | A current action's protected scope sidecar reference, identity, shape, or summary is invalid. | Restore the exact controller-owned sidecar from trusted recovery material, or preserve the orchestration for audit and start a fresh session. Do not infer it from current workspace state. |
| `ORCHESTRATION_INTEGRITY_BASELINE_CHANGED` | The protected scope sidecar is missing or its content no longer matches the issued SHA-256 digest. | Restore the exact issued sidecar, or preserve the session and start a fresh one. Do not regenerate it after execution. |
| `ORCHESTRATION_SCOPE_EXCEEDED` | A bounded ID set, record or file count, protected scope sidecar, or persisted work order exceeds its safety limit. | Archive or split the record store the message names, then start a safely bounded action. The guards cap record and file counts as well as the 8 MiB scope sidecar and the 256 KiB public work order. |
| `ORCHESTRATION_SCOPE_INVALID` | A workspace record the controller must fingerprint to bound or verify an action has a missing, oversized, or duplicated id, or cannot be canonically JSON-encoded. | Repair the reported record store (evidence manifest, candidate store, source-request store, or lifecycle audit) so every record is canonical JSON carrying a unique, non-empty, bounded id, then rerun the refused `next` or `submit`. |
| `WORK_ORDER_INVALID` | The persisted controller-owned work order under `runs/orchestrations/<orchestration_id>/work-orders/` is missing, oversized, unsafe to read, or not a JSON object. | Restore the exact controller-owned work order under `runs/orchestrations/<orchestration_id>/work-orders/` and resume the same action, or preserve the session for audit and start a fresh orchestration. Never hand-write a work order. |
| `ORCHESTRATION_EVENTS_INVALID` | A line in the retained append-only event log is unreadable or is not a JSON object. | Restore the exact retained `runs/orchestrations/<orchestration_id>/events.jsonl` from trusted recovery material; if no clean copy exists, preserve the session for audit and start a fresh orchestration. Do not hand-edit the append-only event log to clear the refusal. |
| `ORCHESTRATION_WRITE_FAILED` | The controller could not persist or fingerprint a session artifact. | Restore workspace write access or free space, then retry the idempotent command. |
| `ORCHESTRATION_TRUSTED_INPUT_UNSAFE` | A trusted static workspace input is a link, a special file, or an unbounded tree. | Replace links or special files with bounded regular files/directories under the trusted workspace inputs, then retry. Keep generated research output under its documented writable paths. |
| `ORCHESTRATION_TRUSTED_INPUT_CHANGED` | Trusted static workspace inputs no longer match the fingerprint bound when the action was issued. | Restore the issued static inputs and retry the same pending action. If the change was intentional, start a new orchestration session from the updated workspace instead of editing parent state. |
| `ORCHESTRATION_LEGACY_ACTION_UNBOUND` | A pending action has no original controller-owned trusted-input binding. | Preserve the action and its evidence. Explicitly finish or abandon its child, then use `orchestrate abandon` before starting new work. Replay cannot invent the original criteria. |
| `RESULT_UNREADABLE` | The `--result-file` path could not be read. | Pass `submit --result-file` a path that exists and is readable, then resubmit the same action id. |
| `CANDIDATE_STORE_INVALID` | The discovery candidate store has a malformed line, a duplicate or unbounded `candidate_id`, or an invalid lifecycle state. | Fix `sources/discovery/candidates.jsonl`, or the configured `integrations.discovery.candidate_store_path`, so every line is a JSON object with a unique bounded `candidate_id` and a lowercase lifecycle state. |
| `SOURCE_REQUESTS_INVALID` | The source-request store or its append-only attempt audit is malformed. | Fix `sources/source-requests.jsonl` so every line is a JSON object; its sibling `sources/source-request-attempts.jsonl` is append-only audit, so restore that file rather than rewriting it. |
| `ARTIFACT_PATH_INVALID` | A workspace path the controller must name resolves outside the project root. | Bring the reported path back under the project root: correct the `research.yml` setting that points outside it, or replace a symlinked or mounted workspace subtree with a real directory. |
| `FINAL_VERDICT_REQUIRED` | `finish` omitted the terminal verdict. | Pass `--final-verdict complete`, `blocked_on_sources`, `no_ship`, or `failed`. |
| `EVENT_DATA_INVALID` | `event --data-json` was not a JSON object. | Pass a JSON object or omit `--data-json`. |
| `COVERAGE_REQUIRED` | `question_resolve.py answer --require-coverage` could not find the selected coverage manifest. | Initialize or select a coverage manifest under `sources.coverage_dir`, then evaluate it before answering. |
| `COVERAGE_BLOCKED` | The selected coverage manifest evaluated to `blocked` or `pending`, so the answer cannot be marked complete. | Resolve failed required facets with accepted sources or blocking source requests before retrying. |
| `COVERAGE_SOURCE_NOT_ACCEPTED` | `question_resolve.py answer --require-coverage` names an answer that quotes a source no passing coverage facet accepted, or cites only such sources. | Cite and quote accepted sources, or evaluate the named source for a facet with `coverage_manifest.py set-facet --accepted-source-id`. |
| `COVERAGE_MANIFEST_INVALID` | Coverage manifest YAML is malformed, unsafe to select, for another slug, or violates the manifest schema. From `source_requests.py plan-fetch`: a manifest under `sources.coverage_dir` cannot be read or violates the manifest schema, so the source policy for the request is unknown; `details.manifests` lists each path and reason. | Fix the manifest under `sources/coverage/<slug>.yml`. |
| `COVERAGE_MANIFEST_EXISTS` | `coverage_manifest.py init` would overwrite an existing manifest. | Use the existing manifest, choose another slug, or pass `--force` deliberately. |
| `COVERAGE_CLAIM_PROBE_INVALID` | A coverage facet has malformed bounded negative-probe metadata. | Record only `method_or_artifact_existence` probes with arXiv and OpenAlex results, zero exact matches, and the required limitation text. |
| `COVERAGE_FACET_UNKNOWN` | `set-facet` referenced a facet id not present in the manifest. | Choose a facet id from the manifest. |
| `COVERAGE_POLICY_UNKNOWN` | A manifest or template used an unknown evidence path, source policy, freshness policy, or identity policy. | Use the identifiers documented in `docs/evidence-policies.md`. |
| `COVERAGE_TEMPLATE_INVALID` | `init --template` could not read or normalize the declarative template. | Fix the template YAML before initializing the manifest. |
| `QUERY_MISSING` | Retrieval query text is missing. | Provide query terms. |
| `QUESTION_UNKNOWN` | Referenced question slug does not exist. | Use an existing `wiki/questions/` slug. |
| `REQUEST_UNKNOWN` | Referenced source-request id is unknown. | List requests and choose an existing id. |
| `REQUEST_NOT_OPEN` | Discovery was requested for a source request that is no longer open. | Pass an open source request id, or record a new request with `source_requests.py add` for the remaining evidence gap; a fulfilled request is never reopened. |
| `REQUEST_ALREADY_FULFILLED` | `source_requests.py fulfill` named a second source for a request one source already satisfies, or `record-attempt-failure` named a request that is already fulfilled. Inside a delegated acquisition order the answer comes from this action's order claim, which is where its bookkeeping lives until the controller commits it. | A fulfilled request has evidence: it takes no failed attempt and cannot be relinked to another source. Open a new request if the delivered source turned out to be unusable. Re-fulfilling with the same source id stays a no-op. |
| `REQUEST_KIND_INVALID` | A source-request kind id is malformed, or a pack kind was written without its reserved `pack:` prefix. | Use a built-in kind, or a pack kind namespaced like `pack:<pack-name>/<kind-id>`. |
| `REQUEST_KIND_UNDECLARED` | A well-formed namespaced kind is not declared by the workspace's active domain pack. | Declare the kind under `domain_pack.request_kinds`, or use a built-in kind. |
| `REQUEST_SCOPE_INVALID` | A `--scope` or `--match-scope` value is not `key=value`, has a malformed key, or repeats a key. | Pass scope pairs as `key=value` with a lowercase key. |
| `REQUEST_SCOPE_MISMATCH` | A request and the delivered source declare the same scope key with different values. | Fulfil with a source whose provenance scope agrees, or open a request matching the delivered evidence. |
| `REQUEST_SCOPE_MISSING` | Under `fulfill --require-scope`, the delivered source declares no value for a scope key the request carries. | Stamp the sidecar with the request's scope keys, open a replacement request without a scope key the delivering side cannot derive (see "Choosing scope keys" in [source-delivery.md](source-delivery.md); a recorded request's scope is not editable in place), or rerun without `--require-scope`. |
| `REQUEST_SCOPE_UNDECIDED` | Under `question_resolve.py reopen --require-decisive-scope`, the declared scope did not determine at least one request→source pairing; the assignment would have come from the order the requests and sources were supplied. | Declare a scope key that varies between the requests on this question, reopen them in separate calls, or rerun without the flag to accept the reported pairing. The question stays `blocked`. |
| `FACET_SCOPE_CONFLICT` | `set-facet --blocking-request-id` named a request whose scope `facet_id` is a different facet. | Link a request whose scope `facet_id` matches this facet, or open a new request for it. |
| `CANDIDATE_UNKNOWN` | Referenced discovery candidate id is unknown. | List candidates with `discover_sources.py candidates list` and choose an existing id. |
| `CANDIDATE_STATE_INVALID` | A candidate record's lifecycle fields are unknown, unsupported, or contradictory, so its canonical state cannot be read. | Repair the record in `sources/discovery/candidates.jsonl` so its `lifecycle_state`, `status`, and `lifecycle_schema_version` match one canonical state and the current lifecycle contract version documented in `docs/source-discovery.md`. |
| `CANDIDATE_STATE_STALE` | `--expected-state` no longer matches the candidate's state, so another writer moved it first. | Re-read the candidate's current state with `discover_sources.py candidates list`, then rerun the same `candidates` command with `--expected-state` set to that state, and only if the lifecycle state machine still permits the intended change from it. |
| `CANDIDATE_TRANSITION_INVALID` | The requested lifecycle edge is absent from the candidate state machine. | Target a state the envelope's `details.allowed_states` lists, with `candidates transition --to-state` or by acting on a candidate whose current state permits `select` or `reject`. The terminal states `rejected`, `fetched`, and `superseded` are never reopened. |
| `CANDIDATE_CORRELATION_CONFLICT` | A same-state repeat requested different correlation from what the candidate records, or named an unusable replacement. | Repeat the same `candidates` command with the value the candidate already records for the conflicting field, which the envelope's `details` name alongside the requested one, or act on another candidate. A `--superseded-by-candidate-id` replacement must be a different candidate that is not already `rejected` or `superseded`. |
| `SOURCE_UNKNOWN` | Referenced manifest source id is unknown. | Inventory sources and choose an existing source id. |
| `SOURCE_NOT_NORMALIZABLE` | A `--source-id` names a manifest record this package has no extractor for, so `normalize_sources.py` wrote nothing. | Check the record's kind and `raw_paths` with `scripts/source_inventory.py --report`, or write the normalized record by hand to the contract in `docs/normalized-source-format.md` and check it with `scripts/normalize_verify.py --source-id ID`. Drop the id from the selection to normalize the rest. |
| `NORMALIZATION_PROFILE_UNSUPPORTED` | Selected native HTML declares a newer classification revision; the selected batch is refused before normalized-output writes, including force and dry-run. | Use a compatible producer and preserve the retained record and originals. Select only supported sources to continue independent normalization; force cannot downgrade the revision. |
| `SOURCE_NOT_FOUND` | `fetch_sources.py openalex enrich --source-id` named source ids the manifest does not contain. | Run `scripts/source_inventory.py`, or pass a source id from `sources/manifest.jsonl`. |
| `SIDECAR_MISSING` | The provenance sidecar a manifest record points at does not exist, so it cannot be enriched. | Run `scripts/source_inventory.py` to refresh provenance paths, or reacquire the source. |
| `SIDECAR_INVALID` | A provenance sidecar cannot be read or parsed as YAML, or parses to something other than a mapping. | Repair the sidecar or reacquire the source. |
| `TOOLING_MISSING` | A packaged or sibling script is missing. | Restore or upgrade workspace scripts. |
| `INTAKE_FIELD_TOO_LONG` | A question batch includes an over-limit `question`, `text`, `summary`, `context`, or canonical `metadata` field. | Shorten oversized intake fields or metadata before retrying. |
| `INTAKE_TOTAL_CAP_EXCEEDED` | A question batch would exceed `run.max_open_questions_total`. | Resolve, defer, reject, or raise the total cap after reviewing the backlog. |
| `INTAKE_RATE_LIMITED` | A question batch would exceed `run.max_intake_per_hour`. | Retry after the intake window expires or raise the hourly cap deliberately. |
| `INTAKE_BATCH_TOO_LARGE` | An MCP intake call exceeds `run.max_mcp_intake_batch_questions`. | Submit a smaller MCP batch or raise the MCP batch cap deliberately. |
| `HANDOFF_SIGNATURE_INVALID` | A configured handoff secret requires a valid HMAC signature, but the handoff was unsigned or changed. | Sign the handoff with the configured secret, or unset the secret to stay in unsigned compatibility mode. |
| `ACQUISITION_DISABLED` | Optional provider-backed acquisition is disabled. | Enable acquisition explicitly or use manual source delivery. |
| `DISCOVERY_DISABLED` | A provider-backed source-discovery route is disabled. | Explicitly enable discovery and list the concrete provider; offline candidate review remains available. |
| `DISCOVERY_PROVIDER_DISABLED` | A discovery provider route is not allow-listed for the workspace. | Add the provider to `integrations.discovery.providers` or choose an enabled discovery route. |
| `DISCOVERY_NETWORK_ERROR` | A discovery provider request failed due to network or server errors. | Retry later, check network access, or lower request volume. |
| `DISCOVERY_RESPONSE_INVALID` | A discovery provider response was malformed or missing required data. | Retry later or inspect the provider response manually. |
| `DISCOVERY_RUN_ID_INVALID` | The academic-discovery run id is malformed. | Pass a filename-safe active run id. |
| `DISCOVERY_RUN_UNKNOWN` | The requested academic-discovery run does not exist. | Start a fresh run or choose an existing active run. |
| `DISCOVERY_RUN_TERMINAL` | Academic discovery was assigned to a terminal run. | Start a fresh run; terminal run artifacts are immutable. |
| `DISCOVERY_RUN_ID_REQUIRED` | More than one active run makes provider-budget ownership ambiguous. | Pass the exact `--run-id` from the work order. |
| `DISCOVERY_RUN_STATE_INVALID` | Retained run state cannot safely authorize a provider call. | Restore verified run state or start a fresh run before retrying. |
| `DISCOVERY_RUN_RECOVERY_REQUIRED` | The selected run has an interrupted controller mutation. | Recover the run with `run_controller.py recover --run-id <run-id>`, then retry discovery. |
| `ACADEMIC_PROVIDER_ACCOUNTING_UNINITIALIZED` | An active legacy run has no trustworthy academic-provider call baseline. | Preserve the run for audit and start a fresh run; never create the marker or an empty ledger by hand. |
| `ACADEMIC_PROVIDER_ACCOUNTING_INVALID` | The run's accounting marker does not bind the canonical ledger. | Restore the exact trusted marker and ledger, or start a fresh run. |
| `ACADEMIC_PROVIDER_REQUEST_LEDGER_INVALID` | The marked provider-call ledger is missing, linked, unreadable, or malformed. | Restore the provider-call ledger from a trusted backup or start a fresh run; do not reset it. |
| `ACADEMIC_PROVIDER_REQUEST_BUDGET_EXCEEDED` | The next arXiv/OpenAlex transport attempt would exceed the run budget. | Start a new run or deliberately raise the reviewed budget. |
| `ACADEMIC_PROVIDER_REQUEST_LEDGER_WRITE_FAILED` | The call reservation could not be persisted before transport. | Restore workspace write access and retry; no provider call was authorized. |
| `SEARCH_PROVIDER_DISABLED` | No search provider is configured for `discover_sources.py search`. | Configure `integrations.discovery.search` with a fixture, command, or http provider. |
| `SEARCH_PROVIDER_FAILED` | The configured search command or fixture could not produce results. | Check the configured command/fixture path and rerun. |
| `REVIEWER_INVALID` | The reviewer is missing, or is the agent whose answer or search is to be accepted. | Name a person who did not write it. |
| `SEARCH_STORE_INVALID` | `sources/discovery/search-proposals.jsonl` is damaged, or holds events that no command writes in that order. | Restore it from a backup, or move it away and propose again. An approval in a restored file may have been used since: reject every approved search before you run one. |
| `SEARCH_STORE_NOT_WRITTEN` | `sources/discovery/search-proposals.jsonl` could not be written. It is as it was before. | Restore write access or free space, look at the status with `propose_searches.py list`, then repeat the command. |
| `SEARCH_PROPOSAL_UNKNOWN` | No stored search has this id. | Use an id that `propose_searches.py list` shows. |
| `SEARCH_HAS_NO_SERVICE` | The proposal is for a person's own search, because no allowed service fits. | Search yourself, or allow a fitting service and propose again. |
| `SEARCH_ALREADY_DECIDED` | The search is approved already, or it was rejected or sent. | Act on the status that `propose_searches.py list` shows. |
| `SEARCH_NOT_APPROVED` | `propose_searches.py run` named a search without an approval that is still unused. | Ask a person to approve it. An approval counts for one sending. |
| `SEARCH_SERVICE_CHANGED` | `research.yml` has other settings for the service than those the search was approved for. | Restore them, or propose again and have the new proposal approved. |
| `SEARCH_REQUEST_DIFFERS` | The request that was about to be sent is not the approved one. Nothing was sent. | Report this as a defect. |
| `SEARCH_SESSION_ACTIVE` | A managed session is active, so no search is approved or sent. | Finish the session first. |
| `PROVIDER_FAILED` | A `discover_sources.py standards` route was run without a usable fixture snapshot. | Pass a readable local fixture path for the `discover_sources.py standards` provider; that route reads explicit fixture snapshots only and never performs live standards-registry discovery. |
| `JURISDICTION_INVALID` | The workspace jurisdiction profile file is malformed YAML or violates the profile schema. | Fix the profile the message names in `sources/jurisdictions.yml` so it matches the profile schema in `docs/source-discovery.md`, then confirm with `discover_sources.py jurisdictions validate`. |
| `JURISDICTION_UNKNOWN` | No configured profile matches the requested jurisdiction id. | Run `discover_sources.py jurisdictions list` and pass a `--jurisdiction` id it reports, or add that profile to `sources/jurisdictions.yml` and confirm it with `discover_sources.py jurisdictions validate`. |
| `GITHUB_AUTH_REQUIRED` | GitHub returned an authentication-required response. | Set a valid `GITHUB_TOKEN` in the environment, or unset an invalid token to use unauthenticated discovery or acquisition. |
| `GITHUB_RATE_LIMITED` | GitHub rate-limited the request. | Retry later, lower request volume, or set `GITHUB_TOKEN` for a higher rate limit. |
| `GITHUB_REPO_INVALID` | A GitHub acquisition repository, URL, or ref was missing or malformed. | Pass exactly one of `--repo owner/repo` or `--url`, and a valid `--ref` for archive downloads. |
| `GITHUB_NOT_FOUND` | A GitHub repository or ref was not found or is not accessible. | Verify the owner/repo and ref exist and are readable with the current token. |
| `GITHUB_RELEASE_UNAVAILABLE` | No matching GitHub release (latest or `--tag`) was available. | Choose a repository or tag with a published release, or capture a source archive instead. |
| `GITHUB_ARCHIVE_TOO_LARGE` | A GitHub source archive exceeds the configured size limit. | Raise `integrations.acquisition.github.max_archive_bytes` after review, or capture a smaller ref. |
| `GITHUB_ARCHIVE_BUDGET_EXCEEDED` | Archives this run already retained plus the next one would exceed `integrations.acquisition.github.max_archive_bytes`. | Start a new run or raise the reviewed GitHub archive byte budget; it is cumulative across the run, not per archive. |
| `ACQUISITION_PROVIDER_DISABLED` | Requested provider is not allow-listed for the workspace. | Add the provider to `integrations.acquisition.providers` or choose an enabled provider. |
| `ACQUISITION_LIMIT_EXCEEDED` | A single command requested more downloads than the limit allows, or the run has already spent its download budget. | Lower the request count, start a new run when this run has spent its budget, or raise the limit after reviewing provider constraints. |
| `ARXIV_ID_INVALID` | arXiv identifier syntax is invalid. | Pass a versioned post-2007 arXiv id. |
| `ARXIV_RATE_LIMITED` | arXiv refused or throttled the bounded request. | Wait for the provider window, reduce the request rate, and resume the retained action. |
| `ACQUISITION_NETWORK_ERROR` | Provider request failed due to network or server errors. | Retry later, check network access, or lower request volume. |
| `ACQUISITION_RESPONSE_INVALID` | A provider response was malformed or missing required data, or the transport adapter itself returned something unusable. | Retry later or inspect the provider response manually; when the message names the adapter rather than the response, fix the adapter. |
| `ACQUISITION_CONTENT_TOO_LARGE` | A provider response exceeds the configured download byte cap. No raw artifact or sidecar is left behind. | Raise the reviewed byte cap or acquire a smaller source artifact. |
| `ACQUISITION_TLS_FAILED` | A provider endpoint's TLS certificate chain could not be verified, or a command asked to disable verification. Automated acquisition never disables TLS verification. | Use an endpoint with a valid, trusted TLS certificate chain. |
| `ACQUISITION_ARCHIVE_UNSAFE` | Downloaded archive has unsafe paths or unsupported members. | Reject the archive or inspect it outside the workspace. |
| `ACQUISITION_TARGET_EXISTS` | Acquisition target path already exists. | Move or review the existing raw evidence before retrying. |
| `ACQUISITION_ARCHIVE_LIMIT_EXCEEDED` | An arXiv source archive exceeds the fixed member or uncompressed-byte safety limit. Nothing was extracted, and these caps are fixed rather than configuration. | Reject the archive or inspect it manually outside the workspace. |
| `ACQUISITION_RECOVERY_REQUIRED` | An incomplete-acquisition marker already exists for the target, so a new transaction cannot start. | Retry through the acquisition command so the marker-backed output is quarantined safely. |
| `ACQUISITION_RECOVERY_FAILED` | Interrupted acquisition output could not be moved into `.acquisition-quarantine/`. | Preserve the marker-backed output, restore write access, and retry. Do not promote it into evidence manually. |
| `ACQUISITION_MARKER_INVALID` | An acquisition transaction marker is unreadable or does not match its target, so interrupted output cannot be quarantined safely. | Preserve the marker and payload for operator review; do not promote or delete raw evidence automatically. |
| `ACQUISITION_COMMIT_INCOMPLETE` | An acquisition finished without producing both the payload and its provenance sidecar. | Retry the acquisition; marker-backed incomplete output will be quarantined first. |
| `ACQUISITION_WRITE_FAILED` | An acquisition marker, payload, or provenance sidecar could not be written or atomically promoted. | Restore write access or free space, preserve the hidden partial and marker, then retry so marker-backed output can be quarantined safely. |
| `ACQUISITION_PATH_UNSAFE` | An acquisition target, sidecar, marker, `--target-root`, or provider-supplied artifact filename resolves outside the workspace or crosses a symlinked ancestor. Nothing was fetched. | Choose a canonical workspace-relative path under `raw/` without symlinked ancestors. When a registered provider supplied the filename, fix that distribution to return a plain filename inside the target root. |
| `ACQUISITION_METADATA_MISSING` | `web get --standards-metadata` names a file that does not exist. | Write the `--standards-metadata` file before acquiring the web snapshot. |
| `ACQUISITION_METADATA_UNREADABLE` | The `--standards-metadata` file exists but cannot be opened or decoded as UTF-8. | Check the workspace-relative path and file permissions, then retry. |
| `ACQUISITION_METADATA_INVALID` | The `--standards-metadata` file does not parse as JSON or YAML, or is not a mapping. | Fix the standards metadata file to contain one mapping object. |
| `ACQUISITION_DATE_METADATA_INVALID` | A `web get` date flag is malformed: a non-ISO date, a `--valid-for-year` that is not four digits, a `--validity-period` without `start/end` or ending before it starts, or an empty `--date-note`. | Pass the flagged date in its documented form: a `YYYY-MM-DD` date, a four-digit `--valid-for-year`, or a `start/end` `--validity-period`. Omit any date flag you cannot verify. |
| `ACQUISITION_RUN_ID_REQUIRED` | More than one active run exists, so cumulative acquisition-budget ownership is ambiguous. | Pass `--run-id` for the active run that owns this acquisition. |
| `ACQUISITION_RUN_ID_INVALID` | `fetch_sources.py --run-id` is empty, path-like, or otherwise not filename-safe. | Use a filename-safe active run id from `runs/<run-id>/run-state.json`. |
| `ACQUISITION_RUN_UNKNOWN` | No retained run state exists for the requested acquisition run. | Start the run with `run_controller.py`, or pass an existing active `--run-id`. |
| `ACQUISITION_RUN_TERMINAL` | Acquisition was assigned to a run already in a terminal state. | Start a new run before acquiring additional evidence. |
| `ACQUISITION_RUN_STATE_INVALID` | A retained `runs/<run_id>/run-state.json` is unreadable or has an invalid shape, so the cumulative acquisition budget cannot be accounted. Unreadable run state is never counted as an unspent budget. | Repair or recover the retained run-state artifact before acquiring more evidence. |
| `ACQUISITION_RUN_RECOVERY_REQUIRED` | The selected run has an interrupted controller mutation and cannot accept acquisition evidence. | Run `run_controller.py recover --run-id RUN_ID` before retrying acquisition. |
| `PROVIDER_NOT_REGISTERED` | A configured or requested provider id is not a built-in and no valid registration supplies it. | The remediation distinguishes not installed from installed but invalid. Install the distribution into the environment that runs the workspace, or remove the authorization from `research.yml`. |
| `PROVIDER_REGISTRATION_INVALID` | An installed provider entry point imports but its declaration violates the registration contract: bad id, reserved-id or duplicate-id collision, empty `allowed_domains`, malformed credential name, unsupported `provider_api_version`, or `captures_raw`/`quarantine_on_incomplete` not `true`. | The detail names the distribution and every violation. Fix or uninstall the provider distribution; a broken registration is never partially honored. |
| `PROVIDER_REQUEST_INVALID` | A `registered get`/`registered search` request document is not a single JSON object, or the provider's own `validate_request` refused it. | Fix the request document to the shape that provider documents; its refusal reason is carried in the envelope detail. |
| `PROVIDER_PLAN_INVALID` | A registered provider returned a plan violating the envelope: non-HTTPS or unparseable URL, credential placeholder in a URL, undeclared credential name, more planned requests than the per-command cap, or a malformed planned-request/artifact shape. | Report the envelope to the provider distribution's maintainer; nothing was fetched and nothing was written. |
| `ACQUISITION_DOMAIN_NOT_ALLOWED` | An acquisition URL's host is not in the configured allow-list, or `web get` ran with an empty `integrations.acquisition.web.allowed_domains`. | Add the reviewed domain to `integrations.acquisition.web.allowed_domains`, or choose another URL. Distinct from `ACQUISITION_DOMAIN_NOT_DECLARED`, which is a registered provider's own declaration. |
| `ACQUISITION_DOMAIN_NOT_DECLARED` | A planned request's host is outside the registered provider's declared `allowed_domains`. | Nothing was fetched. Either the provider must declare the host in a new release, or the request is out of scope for that provider. |
| `ACQUISITION_PROVIDER_RATE_LIMITED` | Executing the plan would exceed the provider's declared rate limit for the accounting window, or the run's `max_downloads_per_run`. | The remediation states the window and when it clears. Wait for it or start a new run; do not edit the accounting ledger. |
| `PROVIDER_ACCOUNTING_ARGUMENT_INVALID` | A provider-request reservation was attempted with an unusable run directory, request count, or rate-limit declaration. | Fix the caller's arguments. This is a programming error in the calling script, not a workspace-state problem. |
| `PROVIDER_ACCOUNTING_LEDGER_INVALID` | The run's provider-request ledger is unreadable, damaged, or carries a foreign schema or run id. | Preserve the ledger for audit and start a fresh run. A damaged ledger is refused rather than counted as an empty budget, so a corrupted file can never silently restore spent budget. |
| `PROVIDER_ACCOUNTING_WRITE_FAILED` | The reservation could not be appended to the run's provider-request ledger. | Restore write access and free space for the run directory, then rerun. Nothing was fetched: the reservation is written before any network call. |
| `OPENALEX_ID_INVALID` | OpenAlex work id or DOI syntax is invalid. | Pass an explicit OpenAlex work id or DOI. |
| `OPENALEX_RESOLUTION_UNCERTAIN` | OpenAlex query did not resolve to a safe exact work. | Inspect candidates manually and retry with an explicit id or DOI. |
| `OPENALEX_RESOLUTION_AMBIGUOUS` | An OpenAlex `resolve` query matched more than one distinct work with the same exact title. `resolve --allow-unconfirmed` returns the unconfirmed bounded-search report instead of refusing. | Inspect candidates manually, then use `openalex get --id-or-doi` with an explicit OpenAlex ID or DOI. |
| `OPENALEX_AUTH_REQUIRED` | OpenAlex returned an authentication-required response. | Set `OPENALEX_API_KEY` in the process environment and rerun. |
| `OPENALEX_RATE_LIMITED` | OpenAlex rate-limited the request. | Retry later, reduce request volume, or authenticate. |
| `OPENALEX_PDF_UNAVAILABLE` | No usable open-access PDF was available. | Choose another work or deliver the source manually. |
| `NOT_IMPLEMENTED` | Requested provider command is not implemented. | Choose an implemented command or add the missing adapter. |
| `CLAIM_HELD` | Another agent holds the question claim. | Use stale-claim recovery only when appropriate. |
| `CLAIM_NOT_STALE` | A requested claim steal is too early. | Wait or use the configured staleness threshold. |
| `STEAL_THRESHOLD_REQUIRED` | `--steal` lacks `--if-older-than`. | Pass both flags. |
| `STEAL_FLAG_REQUIRED` | `--if-older-than` lacks `--steal`. | Pass both flags. |
| `STEAL_NOT_APPLICABLE` | Steal was requested for an open question. | Remove `--steal`. |
| `STATUS_NOT_CLAIMABLE` | Question status cannot be claimed. | Claim only open questions or stale in-progress claims. |
| `STATUS_NOT_RELEASABLE` | Question status cannot be released. | Release only held in-progress claims. |
| `STATUS_NOT_RESOLVABLE` | Question status cannot be resolved. | Resolve only open or in-progress questions. |
| `STATUS_NOT_REOPENABLE` | Question status cannot be reopened. | Reopen only `blocked` questions. |
| `SOURCE_NOT_NORMALIZED` | A reopen source id has no normalized record yet. | Inventory and normalize the delivered source before reopening. |
| `QUESTION_NOT_CLAIMED` | Resolution requires an explicit claim or override. | Claim the question first or pass `--allow-unclaimed`. |
| `ANSWER_SOURCE_REQUIRED` | Answer resolution lacks cited source ids. | Pass at least one `--source-id` or use `--allow-uncited` deliberately. |
| `ANSWER_PAGE_INVALID` | Answer page path is outside the accepted workspace scope. | Pass a workspace-relative answer page under the wiki root. |
| `ANSWER_PAGE_MISSING` | Referenced answer page does not exist. | Create the answer page before marking the question answered. |
| `REQUEST_NOT_LINKED` | Source request is not linked to the question being blocked. | Link the request to this question slug before using it. |
| `RESOLUTION_REASON_INVALID` | Terminal resolution reason is empty or missing. | Pass a non-empty blocked, deferred, or rejected reason. |
| `VALUE_INVALID` | Required option value is empty. | Pass non-empty option values. |
| `SLUG_INVALID` | Question slug syntax is invalid. | Pass a plain slug, not a path. |
| `SLUG_UNKNOWN` | Question page does not exist. | Use an existing question slug. |
| `PAGE_INVALID` | Question page frontmatter is invalid. | Fix the page frontmatter. |
| `AGENT_ID_INVALID` | `--agent-id` is empty. | Pass a non-empty agent id. |
| `ACQUISITION_URL_UNSAFE` | A requested acquisition URL is not HTTPS, or its hostname is not public. | Use an HTTPS URL with a public hostname. |
| `ACQUISITION_DNS_FAILED` | DNS resolution for the acquisition host failed, or its answer set was not entirely public. | Retry after DNS is healthy or acquire the source manually after review. |
| `ACQUISITION_REDIRECT_LIMIT` | The HTTPS redirect chain exceeded the policy limit before reaching a final URL. | Use the canonical final HTTPS URL or review the redirect chain manually. |
| `ACQUISITION_STATUS_UNEXPECTED` | The origin returned a non-2xx status for an automated acquisition. | Use a source URL that returns a successful 2xx response. |
| `ACQUISITION_MIME_UNEXPECTED` | The response media type did not match the type the acquisition expected. | Use an endpoint that serves the expected media type; do not retain an error page. |
| `GROUNDING_REQUIRED` | `answer --require-grounding` found no usable grounding entries on the question. | Add a grounding frontmatter list whose entries each carry claim, source_id, and exactly one form of evidence: quote (with optional location_hint) or anchor with pointer and expected. |
| `GROUNDING_VERIFIER_REQUIRED` | `verify_quotes.py --write` was asked to stamp verification metadata without a verifier identity. | Pass --verified-by AGENT_ID when writing quote-verification metadata. |
| `GROUNDING_INVALID` | A grounding list or entry has an invalid shape. | Supply a list of mappings with non-empty claim and source_id, and exactly one evidence form: quote or anchor with pointer and expected. |
| `GROUNDING_QUOTE_INVALID` | Quote grounding did not verify, so the requested answer or verifier metadata cannot be written. | Correct the cited source or quote using the per-entry verification results, then retry. |
| `GROUNDING_ANCHOR_INVALID` | At least one failed grounding entry uses a structured anchor, so the requested answer or verifier metadata cannot be written. | Check the cited record's hash-bound structured view, JSON Pointer, and expected value, then retry verification. |
| `ACQUISITION_REDIRECT_UNSAFE` | An HTTPS redirect left the reviewed public-domain policy during acquisition. | Use a source URL whose redirects stay on reviewed public HTTPS domains. |
| `DOMAIN_PACK_INVALID` | The installed or supplied domain pack does not satisfy the pack contract. | Fix the domain pack so it passes evidence-wiki pack validate, then rerun the command. |
| `DOMAIN_PACK_STATE_INVALID` | `domain-packs/.evidence-wiki-state.yml` is missing, unreadable, or not a valid state document. | Restore domain-packs/.evidence-wiki-state.yml from a known-good backup or reinitialize the workspace before refreshing its domain pack. |
| `DOMAIN_PACK_UNTRACKED` | The workspace has an installed pack with no lifecycle state, or one whose identity does not match `research.yml`. | Restore or align the installed pack tree and its research.yml name, version, and contract; then run evidence-wiki pack adopt, and refresh only after adoption succeeds. |
| `DOMAIN_PACK_REFRESH_CONFLICT` | A pack refresh found local edits competing with pack-supplied `config:` or `file:` targets. | Review the reported config: and file: targets, then rerun with a path-specific --keep-local or --accept-pack resolution for each conflict. |
| `DOMAIN_PACK_TRANSACTION_INCOMPLETE` | A previous pack write was interrupted and its transaction is still open. | Run a write-mode evidence-wiki pack command to recover the interrupted transaction; dry-run and doctor only report it. |
| `DOMAIN_PACK_WRITE_FAILED` | A domain-pack write failed at the reported boundary. | Restore write access and free space for the workspace, inspect any reported transaction, then retry the pack command. |
| `ORCHESTRATION_WORKSPACE_HEALTH_CHANGED` | Workspace health or HIGH validation findings changed after the work order was issued, so the action cannot be replayed. | Preserve the session for audit and start a fresh orchestration once the reported workspace findings are repaired; replaying the same action cannot succeed. |

## Step 2: Deploy With Handoff Correlation

Initialize from a setup profile (full schema: [workspace-init-profile.md](workspace-init-profile.md)). Two profile features matter for the chain:

- the optional `handoff` block carries upstream correlation IDs,
- the `questions` list seeds the backlog so research can start immediately.

```yaml
workspace_init:
  schema_version: "0.1"
  target_path: ../my-research-workspace
  handoff:
    task_id: chain-task-0042
    requested_by: planner-agent
    chain_run_id: run-2026-06-09-a
  project:
    name: my-research-workspace
    description: Research workspace for a specific topic.
    owner_goal: Answer the planner's open research questions.
    language: en
  domain_pack:
    enabled: false
  domain_guidance:
    mode: none
    rationale: Generic starter taxonomy is sufficient.
  raw:
    immutable: true
    source_roots:
      - raw/papers
      - raw/links
  claim_strictness: structured_claims
  ingest:
    claim_extraction: true
  outputs:
    supported_formats:
      - markdown
      - json
  integrations:
    git:
      snapshot_user_edits: explicit
  questions:
    - question: What evaluation benchmarks matter for reasoning?
      priority: high
      origin: parent_agent
  assumptions:
    - Generic wiki taxonomy is sufficient for the first setup pass.
  skipped_decisions:
    - No network fetching during initialization.
```

```bash
evidence-wiki init --profile /path/to/workspace-init.yml --dry-run   # preview
evidence-wiki init --profile /path/to/workspace-init.yml             # create
```

### Planner-Driven Domain Pack Creation

If a planner needs a reusable domain pack before deployment and no existing
pack clearly matches, delegate that pre-deploy step to
`skills/domain-pack-create.md`. The skill infers from the orchestrator brief,
drafts guidance-only pack files, runs `evidence-wiki pack validate --path`,
and deploys a smoke workspace with the new pack before returning control to
the deploy step.

The `handoff` block accepts `task_id`, `requested_by`, and `chain_run_id`. All are free-form non-empty strings; at least one must be present; unknown keys are rejected. Accepted values are persisted verbatim into the created workspace's `research.yml` under `project.handoff` and flow through every status report, so upstream systems can correlate workspace state with their own task records.

For high-trust deployments, set `EVIDENCE_WIKI_HANDOFF_SECRET` before `evidence-wiki init` or write a workspace-local `.research-handoff-secret` file. The environment variable wins over the sidecar; blank values mean unsigned compatibility mode. When a secret is configured, init stores only `project.handoff_signature` (`hmac-sha256:<hex>`) beside `project.handoff`; the secret itself is never written to `research.yml`, and the starter `.gitignore` ignores the sidecar. `workspace_status.py` reports `project.handoff_signature_status` as `verified`, `invalid`, `unsigned`, or `unconfigured`.

## PM Subagent Handoff Envelope

The deployed workspace's `project.handoff` block is upstream correlation
metadata. The PM subagent handoff envelope is the per-delegation payload the PM
agent gives to child agents while one controller-managed run is active. It is a
runtime contract, not a new `research.yml` schema, and must contain only
non-secret identifiers, counters, provider names, and workspace-relative paths.

Required envelope fields:

| Field | Meaning |
|-------|---------|
| `task_id` | Upstream task correlation id, copied from `project.handoff` when available. |
| `chain_run_id` | Upstream chain or orchestrator run id, copied from `project.handoff` when available. |
| `run_id` | PM controller run under `runs/<run_id>/run-state.json`. |
| `domain_pack` | Domain pack name/version or `null` when the generic starter guidance is used. |
| `evidence_paths` | Workspace-relative raw, manifest, normalized, request, candidate, or report paths the delegate may read or update. |
| `question_batch` | Question slugs or intake batch metadata assigned to this delegate. |
| `budgets` | Per-run limits from `workspace_status.py` plus any remaining counters the PM is enforcing. |
| `provider_policy` | Separate discovery and acquisition lists containing only concrete provider IDs already authorized by `research.yml`; an empty phase list means that network phase is unavailable. |
| `delivery_modes` | Optional non-network delivery strategies such as `manual`; strategy and delivery labels are never provider authorization. |

All child agents for one PM run use the same `run_id` and one
`runs/<run_id>/run-state.json`. Child agents use distinct `agent_id` values only
for attribution in claim, resolve, discovery, acquisition, event, and report
records; they do not create sibling run-controller artifacts for the same PM
run.

Delegation by phase:

- **Discovery** receives `run_id`, `question_batch`, open source-request paths,
  candidate paths, `domain_pack`, `budgets`, and discovery-capable
  `provider_policy.discovery`. It writes candidate records and selection/rejection
  audit trails only; candidates are not evidence.
- **Acquisition** receives selected candidates or source-request routes,
  `evidence_paths`, `provider_policy.acquisition`, and the same `run_id`. It delivers raw
  files with provenance sidecars, inventories and normalizes them, fulfills
  source requests, and reopens blocked questions when normalized evidence exists.
- **Research** receives `question_batch`, normalized `evidence_paths`,
  `budgets`, and the same `run_id`. It claims and resolves assigned questions
  through `question_claim.py` and `question_resolve.py`.
- **Verification** receives export, status, lint, run-report, citation
  verification, and publication-readiness paths plus the same `run_id`. It
  reads `workspace_status.py --run-id RUN_ID --format json`, `run_report.py
  --run-id RUN_ID --format json`, `export_answers.py --format json`, and
  `publication_readiness.py --format json` to decide whether the PM may ship
  results.

If the PM cannot spawn, contact, or delegate to a required child agent, it must
leave a durable controller trail and stop in a terminal state. It must never
silently stop after an attempted delegation. First append a non-secret event:

```bash
python3 scripts/run_controller.py event \
  --run-id run-2026-06-29T010203Z \
  --agent-id pm-agent \
  --event-type delegation_failed \
  --message "Could not spawn discovery child agent." \
  --data-json '{"phase":"discovery","delegate_role":"discovery","outcome":"child_spawn_failed","recoverable":false}' \
  --format json
```

Then finish the run as `failed` when orchestration or tooling broke:

```bash
python3 scripts/run_controller.py finish \
  --run-id run-2026-06-29T010203Z \
  --agent-id pm-agent \
  --final-verdict failed \
  --reason "Could not spawn discovery child agent." \
  --format json
```

Use `no_ship` instead when delegation is impossible because policy or provider
constraints make the requested result unpublishable, not because tooling broke:

```bash
python3 scripts/run_controller.py finish \
  --run-id run-2026-06-29T010203Z \
  --agent-id pm-agent \
  --final-verdict no_ship \
  --reason "No allowed provider can satisfy the requested fetch policy." \
  --format json
```

Finally verify the terminal state through the aggregate status surface:

```bash
python3 scripts/workspace_status.py --run-id run-2026-06-29T010203Z --format json
```

The status document must expose `run_controller.terminal: true`,
`run_controller.final_verdict`, `run_controller.blocking_reason`, and the
failure count when the verdict is `failed`.

## Step 3: Deliver Sources

Place evidence files under the configured `raw/` source roots, then from the workspace root:

```bash
python3 scripts/source_inventory.py --report
python3 scripts/normalize_sources.py
```

Orchestrators that need a parseable inventory handoff should request JSON mode:

```bash
python3 scripts/source_inventory.py --report --format json
```

The JSON inventory report uses the shared error envelope on fatal failures. A
dry run without `--report` continues to stream manifest records as JSONL.

Raw files are immutable once delivered; add newer versions as new files. The status document's `sources.unnormalized` count (step 5) reports how much delivered evidence is not yet searchable.

Automated deliveries follow the full delivery contract in [source-delivery.md](source-delivery.md): target roots by evidence kind, atomic delivery, and a `.provenance.yml` sidecar next to every delivered artifact (origin URL, license, retrieval time, agent id, checksum). Sidecar provenance is merged into the manifest, propagated into normalized records, and surfaces in exported citations.

If a workspace is configured for optional acquisition, fetch agents must also
follow [acquisition.md](acquisition.md): acquisition is disabled by default,
provider IDs are allow-listed, downloads stay under `raw/`, and provider terms
plus license uncertainty must be surfaced before handoff. The executable
fetch-agent playbook is `skills/research-acquire.md`.

Before acquisition, an optional discovery stage can propose candidate sources
without fetching them. [source-discovery.md](source-discovery.md) defines the
`source_candidate` schema (durably stored in `sources/discovery/candidates.jsonl`),
its trust and reasoning fields, `network_io_executed`, and the shared policy fields
`evidence_path`, `source_policy`, `freshness_policy`, and `identity_policy`.
Official-source evaluation records also carry `evidence_areas`,
`source_request_id`, `selection_status`, and `fetch_status` so discovery,
selection, rejection, and pending manual delivery are visible from
`sources/discovery/candidates.jsonl`.
Every durable candidate has exactly one origin: `request_id`, `seed_source_id`,
or the exploratory `discovery_run_id`. Candidates are proposals, not evidence:
they become evidence only when a candidate selected for a source request
(`selected_for_request_id`) is fetched into `raw/` with a provenance sidecar
through the delivery and acquisition contracts above.

For parent-managed discovery and candidate review, the work order records a
bounded SHA-256 content fingerprint of every configured raw root (at most
10,000 files and 2 GiB) and the exact digest of the evidence manifest (at most
32 MiB). Submission recomputes both, so matching record counts, sizes, or
timestamps cannot conceal a rewrite. Discovery must add request-scoped records
to the exact configured candidate store; review must select a scoped candidate
with an enabled acquisition route. Candidate records and their audit trail may
change in these phases, but `raw/` and existing `sources/manifest.jsonl`
content must remain unchanged until a distinct acquisition work order.

Autonomous source delivery must close the candidate lifecycle before any fetch:

```bash
python3 scripts/discover_sources.py --format json candidates list --request-id req-1a2b3c4d5e
python3 scripts/discover_sources.py --format json candidates transition --candidate-id cand-1a2b3c4d5e --expected-state proposed --to-state reviewed --reason "authority and evidence fit reviewed" --actor agent-pm --run-id run-2026-07-11T120000Z
python3 scripts/discover_sources.py --format json candidates select --candidate-id cand-1a2b3c4d5e --expected-state reviewed --request-id req-1a2b3c4d5e --reason "official_primary trust tier satisfies the linked source policy" --actor agent-pm --run-id run-2026-07-11T120000Z
python3 scripts/discover_sources.py --format json candidates reject --candidate-id cand-9z8y7x6w5v --expected-state proposed --reason "lower-trust duplicate of the selected source" --actor agent-pm --run-id run-2026-07-11T120000Z
```

The selected candidate's `trust_tier` and policy fit belong in the selection
reason, discarded candidates need concrete rejection reasons, and the later
provider command must carry both `--request-id req-1a2b3c4d5e` and
`--candidate-id cand-1a2b3c4d5e`. A `manual_review` facet policy verdict during
an autonomous run is an in-run repair signal: re-review, select, restamp,
rerun `source_inventory.py --report` and `normalize_sources.py` for the affected
source ids, then rerun the coverage/readiness gate. Do not treat it as a wait-for-human state.

The canonical lifecycle states are `proposed`, `reviewed`, `selected`,
`rejected`, `deferred`, `fetched`, `failed`, and `superseded`. Orchestrators
must use the transition table in [source-discovery.md](source-discovery.md),
send `--expected-state` from the freshly read record, and stop on
`CANDIDATE_STATE_STALE`, `CANDIDATE_TRANSITION_INVALID`, or
`CANDIDATE_CORRELATION_CONFLICT` rather than retrying blindly. `rejected`,
`fetched`, and `superseded` are terminal. A completed delivery transitions
`selected` to `fetched` only after inventory has produced the cited
`--source-id`; acquisition failure transitions `selected` to `failed` with its
reason. In a managed action this transition is reserved for a definitive
failure of that candidate route. A retryable dependency, local tool, or
provider condition leaves it `selected` so the same action can be replayed.
Every applied transition records actor, prior/new state, reason,
request/run/candidate/source correlation, and UTC time in the append-only audit.
After a canonical route failure, the parent returns to planning; only controller
route exhaustion can terminate the session as `blocked_on_sources`.

The discovery command surface is `scripts/discover_sources.py`, with read-only
`search`, `legal`, `github`, `authors`, and `companions` subcommands. Discovery is disabled by
default: until `integrations.discovery.enabled: true` opts the workspace in,
every command refuses with `DISCOVERY_DISABLED` before any network I/O.

The `github` subcommand is implemented: when discovery is enabled it searches
GitHub repository metadata through a bounded, transport-injected adapter, writes
ranked `source_candidate` records to `sources/discovery/candidates.jsonl`, and
records `network_io_executed: true`. It still never clones a repository,
downloads an archive, or reads file contents, and `GITHUB_TOKEN` is read from the
environment only (never stored or emitted). The `search` subcommand is also
implemented through a provider-neutral interface (`fixture`, `command`, or `http`
backend configured under `integrations.discovery.search`; no commercial API is
hard-coded). It **plans by default**: it expands the research need into a small,
bounded set of explained queries (read-only, no network — explainable before any
backend is contacted) and runs them only with `--execute`, refusing with
`SEARCH_PROVIDER_DISABLED` when execution is requested but no provider is
configured. Results are **ranked by the documented trust-tier policy**, not the
provider's ordering: official sources (`.gov`/`.mil`, the optional
`integrations.discovery.search.official_domains` list, an official/legal
allowlist, or a provider `official` hint) outrank higher-ranked generic pages;
suspicious downloads, mirrors, and lower-trust duplicates of an official source
are emitted with `recommended_action: reject` and rationale. The `legal`
subcommand is also implemented: it is profile-driven (reads a jurisdiction profile
from `sources/jurisdictions.yml`, validated by `discover_sources.py jurisdictions
validate`), plans official-source-first legal queries by default, and with
`--execute` ranks candidates so official gazette/legislature/regulator/court
sources outrank aggregators while recognized secondary legal databases are kept as
supplemental. The `authors` subcommand extracts a bounded author seed list (name,
ORCID, affiliation, source, confidence) from a normalized paper source and any
provider author metadata, read-only and with no network I/O; it never infers
personal data. With `--discover-publications` it resolves each seed author to an
OpenAlex identity (by ORCID when present, otherwise by name) and proposes that
author's other works as related-publication candidates, ranked by identity
confidence, topical similarity to the analyzed paper, year, citations, and
open-access availability — clearly flagging ambiguous name matches and rejecting
out-of-scope works while never downloading anything. In all cases discovery never
fetches the candidate it proposes — acquisition selection stays explicit. The
agent playbook for the discovery stage is
[skills/research-discover.md](../skills/research-discover.md): plan read-only,
review candidate trust tiers and rationale, prefer official sources for legal
questions, select explicitly, run `plan-fetch`, and hand off to `research-acquire`
only for selected candidates.

```bash
python3 scripts/discover_sources.py --format json search --query "emissions reporting" --jurisdiction us-federal   # plan only
python3 scripts/discover_sources.py --format json search --query "code of federal regulations" --domain-allow govinfo.gov --execute
python3 scripts/discover_sources.py --format json legal --jurisdiction us-federal --topic "emissions reporting"
python3 scripts/discover_sources.py --format json github --query "retrieval augmented generation"
python3 scripts/discover_sources.py --format json authors --source-id paper:2601.00001v1
python3 scripts/discover_sources.py --format json authors --source-id paper:2601.00001v1 --discover-publications --max-results 10
```

Reviewing and selecting candidates is a separate, offline `candidates`
subcommand that reads and updates `sources/discovery/candidates.jsonl` and never
contacts a provider (it runs even when discovery is disabled). `select` only
links a candidate to a source request — or mints one with `--create-request` —
and `reject` records a reason; neither fetches. `transition` handles review,
deferral, acquisition success/failure, and supersession bookkeeping without
performing acquisition. Every applied change writes an atomic, lock-guarded
state update plus a durable event to `sources/discovery/audit.jsonl`:

```bash
python3 scripts/discover_sources.py --format json candidates list --status new
python3 scripts/discover_sources.py --format json candidates list --state proposed
python3 scripts/discover_sources.py --format json candidates transition --candidate-id cand-1a2b3c4d5e --expected-state proposed --to-state reviewed --reason "review complete"
python3 scripts/discover_sources.py --format json candidates select --candidate-id cand-1a2b3c4d5e --expected-state reviewed --request-id req-1a2b3c4d5e
python3 scripts/discover_sources.py --format json candidates reject --candidate-id cand-other0000 --expected-state proposed --reason "lower-trust mirror of the official source"
```

After review, `scripts/workspace_status.py --format json` exposes a top-level
`candidates` section with lifecycle counts by evidence path, trust tier,
`selection_status`, `fetch_status`, recommended action, official candidates,
aggregator candidates, selected/request-linked status, fetched status, and
rejection reason. R6-style evaluations can inspect that status block after
selection/rejection and before acquisition to prove ranking and rejection
behavior happened without treating candidates as fetched evidence.

Evidence gaps flow the other way as structured source requests (`sources/source-requests.jsonl`, managed by `scripts/source_requests.py`). A fetch agent's loop is:

```bash
python3 scripts/source_requests.py list --status open --format json
python3 scripts/source_requests.py plan-fetch \
  --request-id req-1a2b3c4d5e \
  --candidate-id cand-1a2b3c4d5e \
  --format json
# ... deliver the requested files with provenance sidecars ...
python3 scripts/source_inventory.py --report
python3 scripts/normalize_sources.py --all   # --source-id ID1 --source-id ID2 inside an orchestration action
python3 scripts/source_requests.py fulfill --request-id req-1a2b3c4d5e --source-id paper:2601.00001v1
```

`plan-fetch` is read-only and emits provider command suggestions with
`network_io_executed: false`. Orchestrators must still enforce the acquisition
configuration before running a suggested provider command. A managed
acquisition work order must repeat `--candidate-id` for its exact candidate
scope; the planner rejects unknown, non-selected, and request-mismatched IDs and
does not emit other selected candidates from the same request. When a request has
discovery candidates selected for it (`candidates select`, above), `plan-fetch`
also returns a `candidate_routes` array — an explicit `fetch_sources.py` command
for arXiv/OpenAlex/GitHub candidates, or a manual-delivery target for
official-legal/web/dataset candidates. Selected
candidate routes become the sole executable plan (`routing_basis:
selected_candidates` and an empty heuristic `routes` list), so managed workers
cannot accidentally use an unscoped request-level command. For academic paper candidates, selected
route records copy provider-neutral `paper` metadata plus
`candidate_network_io_executed` and `provider_budget`; the planner prefers those
fields over URL parsing so OpenAlex/arXiv candidates produce exact existing
`fetch_sources.py` syntax without inventing commands. Warnings identify unknown
license metadata, non-open-access OpenAlex records, and uncertain provider
resolution before acquisition runs. When linked coverage facets name the request
in `blocking_request_ids`, the response includes `policy_source:
coverage_manifest`, report-level `policy_facets`, and route-level
`policy_alignment`/`policy_min_trust_tier`; warnings identify low-trust or
evidence-path-mismatched selected candidates (see
[source-delivery.md](source-delivery.md)). While any coverage manifest cannot be
read or is not valid, `plan-fetch` refuses with `COVERAGE_MANIFEST_INVALID`
instead of planning without its policy.

For negative academic claim probes, orchestrators may run bounded provider
queries such as `fetch_sources.py openalex resolve --allow-unconfirmed`. A
normal unconfirmed result can be copied into coverage `claim_probe` metadata,
but it must not be treated as a delivered source, citation, or global
nonexistence finding.

When `research-acquire` fulfills a request linked to blocked question slugs, it
reopens those questions with `scripts/question_resolve.py reopen --slug SLUG
--agent-id AGENT --source-id MANIFEST_ID`, which refuses (`SOURCE_NOT_NORMALIZED`)
until the fulfilled manifest source also has a normalized record. `fulfill` only
links the source to the request; `reopen` is the deterministic verb that moves
the question `blocked` → `open` and attaches the delivered `source_id`.

That is the providers-mode sequence, where both verbs write as they run. Under
`orchestration.acquisition: delegated` the same two calls are made in the same
order and run the same checks, but inside the pending delegated acquisition
order neither writes: each files a claim under `runs/order-claims/` (see
"Delegated Acquisition Fields" above), so the request stays `open` with a null
`source_id` and the question stays `blocked` with its `blocked_reason` and
`blocking_request_ids` intact until the controller accepts the submission. Read
the workspace accordingly for the rest of the order. `list --status open` keeps
returning a claimed request as open and `question_status.py` keeps counting the
question as blocked, so neither is evidence the acquirer skipped the work. A
second `reopen` of the same slug is accepted and merged into the claim rather
than refused `STATUS_NOT_REOPENABLE`, because the page whose status would have
refused it never moved.

## Step 4: Inject Questions Mid-Run

A planner can add validated question batches to a *running* workspace at any lifecycle point; seeding at deploy time is not the only entry path. From the workspace root:

```bash
python3 scripts/intake_questions.py --from-file batch.yaml --dry-run   # preview as JSON
python3 scripts/intake_questions.py --from-file batch.yaml --format json
```

Or through the package CLI from outside the workspace:

```bash
evidence-wiki questions add --target my-research-workspace --from-file batch.yaml
```

The batch document carries `schema_version`, an optional `handoff` correlation block, optional `handoff_signature`, and a `questions[]` list (`question` required; `text` alias, `id`, `priority`, `origin`, `summary`, `context`, and bounded `metadata` optional). `metadata` is a non-empty JSON-scalar/nested-mapping namespace capped at 8192 canonical UTF-8 bytes, depth 8, and 128 nodes; it is persisted caller-controlled policy input, not evidence or a place for secrets. When a handoff secret is configured, any batch with a `handoff` must include a valid `handoff_signature`; unsigned or tampered batches fail with `HANDOFF_SIGNATURE_INVALID` before anything is written. The handoff signature covers the correlation block, not question fields. The whole batch is validated before anything is written; `question`/`text` and `summary` are capped at 1024 UTF-8 bytes, and `context` is capped at 8192 UTF-8 bytes. Metadata-bearing items deduplicate by normalized question text plus canonical metadata, while omitted metadata keeps the legacy text-only wildcard; every created/skipped result carries `item_index` for correlation without echoing metadata. After deduplication, intake enforces `run.max_open_questions_total` and `run.max_intake_per_hour`; cap failures return `INTAKE_FIELD_TOO_LONG`, `INTAKE_TOTAL_CAP_EXCEEDED`, or `INTAKE_RATE_LIMITED` and write nothing. MCP intake also rejects oversized transport batches before delegation with `INTAKE_BATCH_TOO_LARGE` when `questions[]` exceeds `run.max_mcp_intake_batch_questions`. Created pages pass lint and appear in `question_status.py` and `workspace_status.py` immediately. The full batch and report schemas are in [question-api.md](question-api.md).

## Step 5: Poll Status And Detect Completion

```bash
python3 scripts/workspace_status.py --format json
python3 scripts/workspace_status.py --check-complete --format json
python3 scripts/workspace_status.py --check-complete --format json \
  --questions-processed-this-run 0 \
  --source-requests-opened-this-run 0 \
  --releases-this-run 0 \
  --discovery-results-this-run 0 \
  --acquisition-downloads-this-run 0 \
  --github-archive-bytes-this-run 0 \
  --academic-provider-requests-this-run 0 \
  --web-downloads-this-run 0 \
  --manual-url-deliveries-this-run 0
```

The status document schema is specified field by field in [workspace-status.md](workspace-status.md). The readiness verdict is one of:

- `complete`: all questions resolved, validation checks pass.
- `in_progress`: actionable questions remain.
- `blocked_on_sources`: only blocked questions remain, and each blocked question has `blocking_request_ids` linked to valid open source requests. The verdict reasons name those linked open request IDs, so the orchestrator can route them to a fetch agent and resume per [source-delivery.md](source-delivery.md). A blocked question with no linked open request is `attention_required`, because the acquisition gap is not actionable from artifacts.
- Clean blocking rule: blocked question with no linked open request is `attention_required`.
- `attention_required`: smoke validation failed, lint reported HIGH issues, or a blocked question has missing, closed, or unrelated `blocking_request_ids`.
- `attention_required`: smoke validation failed or lint reported HIGH issues; the workspace needs maintenance before results can be trusted.

`--check-complete` maps verdicts to exit codes: `0` complete, `1` in progress, `3` blocked on sources, `4` attention required, and `2` workspace unreadable. A polling loop can branch on those exit codes directly. Budget exhaustion is reported separately as `readiness.budget_state.should_stop` and `readiness.budget_state.stop_reasons` inside an `in_progress` payload, so read those fields on exit `1` when per-run counters are supplied.

## Step 6: Collect Results

```bash
python3 scripts/export_answers.py --format json
python3 scripts/publication_readiness.py --format json
python3 scripts/publication_readiness.py --format json bundle --run-id <run_id>
evidence-wiki questions export --target my-research-workspace   # equivalent
```

The export gives downstream agents everything without reading the wiki: per question, the answer summary, the workspace-relative `answer_page`, the grounding `source_ids`, and `citations[]` resolving each source id against the manifest (raw paths, normalized record, title, provenance `origin_url`/`license`, and academic venue/status metadata when present). Coverage-required answers carry `coverage_status`, `coverage_verdict`, `coverage_facets`, `failed_facets`, `linked_source_requests`, `missing_source_request_ids`, and `unconfirmed_claims` so a downstream agent can distinguish grounded, blocked, out-of-scope, request-backed, and bounded unconfirmed facets. Blocked questions carry `blocked_reason`, `blocking_request_ids`, linked `blocking_requests`, and `missing_blocking_request_ids`, while verified answers carry `confidence`/`evidence_strength` when the verification pass (`skills/research-verify.md`) recorded them. The envelope repeats `project.handoff` so results correlate with upstream task records, and missing answer pages or unknown source ids surface as `warnings[]`, never crashes. When a handoff secret is configured, export first verifies `project.handoff_signature` and refuses unsigned or changed handoff metadata with `HANDOFF_SIGNATURE_INVALID`. Field-by-field schema: [question-api.md](question-api.md).

`scripts/question_status.py --format json` remains available as the lighter backlog-counts surface.

Publication readiness is the final local publication gate. It reports
`network_io_executed: false` and one of `ship`, `no_ship`,
`blocked_on_sources`, or `attention_required`. Reasons are grouped under
`coverage`, `source_quality`, `discovery_quality`, `citation_identity`,
`currentness`, `curation`, and `safety`. The `bundle --run-id` command writes
`runs/<run_id>/evaluation/` with `publication-readiness.json`, status, export,
lint, citation verification, candidate summary, and source-request summary
artifacts. Supervisors should cite those files instead of chat logs.

### Official-Source Regression Replay

The network-free official-source replay fixture is
`tests/fixtures/official-source-regression-workspace`. Replay it from a copied workspace in
this order so the final verdict is derived from artifacts rather than narrative:

```bash
.venv/bin/python scripts/source_inventory.py --report --format json
.venv/bin/python scripts/coverage_manifest.py evaluate --slug official-source-regression --format json
.venv/bin/python scripts/export_answers.py --format json
.venv/bin/python scripts/workspace_status.py --check-complete --format json
.venv/bin/python scripts/publication_readiness.py --format json
.venv/bin/python scripts/run_report.py --run-id run-2026-07-04-official-source --format json
```

The expected terminal workspace verdict is `blocked_on_sources`: answered
questions keep their official citations, while blocked questions carry
`blocking_request_ids` linked to open source requests.
Selected official web candidates should keep `fetch_status` set to
`pending_manual_delivery` until the canonical raw HTML and provenance sidecar
arrive.

### PM Supervisor Checklist

Before finishing a PM-controlled run as publishable, verify these artifact-backed
checks:

- run-state created by `run_controller.py start` for the active `run_id`;
- candidates ranked by evidence path and trust tier, with lower-trust rejects kept in the candidate store;
- selected candidates fetched or explicitly blocked through source requests;
- coverage evaluated for every required high-stakes facet;
- status polled with `workspace_status.py --run-id RUN_ID --format json`;
- export generated with `export_answers.py --format json`;
- publication readiness run with `publication_readiness.py --format json`;
- secret scan clean in the publication-readiness `safety` category;
- final verdict recorded in the run-controller terminal state.

Explicit no-ship triggers include `no_ship`, `blocked_on_sources`, or
`attention_required` from publication readiness; failed coverage, citation
identity mismatch, stale currentness, missing curation metadata for cited
automated web deliveries, rejected or missing required sources, and any secret
leak finding. Copy the trigger into the run-controller finish reason rather than
hiding it in prose.

Academic runs that need publication-grade citation identity can also emit a
separate citation-verification artifact:

```bash
python3 scripts/verify_citations.py --format json
python3 scripts/verify_citations.py --format json --source-id paper:2601.00001v1
python3 scripts/verify_citations.py --format json --live --provider arxiv
python3 scripts/verify_citations.py --format json --live --provider openalex
```

Default mode is network-free and scans citation-bearing academic manifest and
normalized records. It reports `verified` only when local arXiv/OpenAlex/DOI
metadata is backed by acquisition provenance from `fetch_sources.py/arxiv` or
`fetch_sources.py/openalex`; otherwise valid local metadata is
`skipped_no_live`. Live mode re-resolves IDs against the selected provider only
when `integrations.acquisition.enabled: true` and the provider is allow-listed.
The report's `overall_result` is `verified` only when every selected citation is
verified; otherwise it is `no_ship`, with per-source `mismatch`, `not_found`,
`skipped_no_live`, or `insufficient_metadata` reasons. Provider request URLs and
API keys are never serialized into the artifact or error envelope.

## Optional MCP Surface

MCP-speaking orchestrators may use the stdio server instead of shelling out for
the read/append-only surfaces:

```bash
evidence-wiki serve-mcp --target my-research-workspace
```

The server exposes `workspace_status`, `question_status`, `query_index`,
`intake_questions`, `export_answers`, `source_requests_list`, and
`search_proposals`. It returns the same JSON payloads as the scripts in MCP `structuredContent`; the scripts and
package CLI remain the canonical contract. Boundary and handshake details:
[mcp-server.md](mcp-server.md).

Threat model: the MCP server assumes a trusted single-client stdio subprocess.
It has no built-in authentication and must not be bridged to a network transport
or shared among untrusted peers. See the threat-model section in
[mcp-server.md](mcp-server.md) before deploying it behind any mediator.

## The Research Agent Run Loop

Between steps 4 and 5, the research agent works the backlog unattended following `skills/research-run.md`. The deterministic state lives in three machine surfaces an orchestrator can also use directly:

**Question claiming and resolution** (`scripts/question_claim.py`, `scripts/question_resolve.py`): multiple agents share one backlog without duplicating work. `claim --slug S --agent-id A` transitions `open` to `in_progress` and writes `claimed_by`/`claimed_at` atomically under a per-question lock file at `wiki/questions/.locks/<slug>.lock`; that stable lock survives temp-file replacement of the question page, so competing agents always re-read current state before mutating it. A question held by another agent is refused with exit `3` and a machine-readable refusal naming the holder. `release --slug S --agent-id A` reverts to `open`. Stale-claim recovery is orchestrator-mediated and never automatic: `claim --steal --if-older-than HOURS` transfers only claims older than the threshold. `question_resolve.py answer|block|defer|reject --slug S --agent-id A ...` applies terminal outcomes under the same stable lock, requires the same holder unless `--allow-unclaimed` is explicit, validates answer pages/source IDs/source requests, requires at least one `--source-id` for `answer` unless `--allow-uncited` is explicit, and can require a passing coverage manifest for high-stakes answers with `--require-coverage`. Coverage-gated answers should also carry `grounding` entries and use `--require-grounding`. An entry carries exactly one of two forms: a quote (`claim`, `source_id`, `quote`, optional `location_hint`), checked by containment against the normalized record body; or an anchor (`claim`, `source_id`, `anchor` with `pointer` and `expected`), where `pointer` is an RFC 6901 JSON Pointer resolved against the cited record's hash-bound structured-view sidecar and `expected` is checked by canonical equality rather than containment. Anchors are the right form for structured evidence, where a quote proves only that the record contains some sentence, not that the claim's value is in it; see [question-api.md](question-api.md) for both shapes and [normalized-source-format.md](normalized-source-format.md) for the sidecar. An orchestrator writes grounding through the package rather than editing question frontmatter itself — `question_resolve.py --project-root ROOT grounding set --slug S --from-file F --agent-id A` writes the block under the question's own lock, and `answer --grounding-file F` applies grounding and the resolution in one atomic write. Note `--project-root` precedes the subcommand. The resolver invokes `scripts/verify_quotes.py` logic and refuses before writing terminal state: missing grounding is `GROUNDING_REQUIRED`, an unreadable or malformed grounding file is `GROUNDING_FILE_INVALID`, a bad entry shape is `GROUNDING_INVALID`, and verification failures are `GROUNDING_QUOTE_INVALID` when every failed entry is quote-form or `GROUNDING_ANCHOR_INVALID` when any failed entry is anchor-form. `--coverage-manifest PATH` selects a workspace-relative manifest under `sources.coverage_dir`; without `--require-coverage`, it does not gate ordinary answers. A successful gated answer records `coverage_required: true`, `coverage_manifest: sources/coverage/<slug>.yml`, `grounding_required: true`, and `answered_by` in question frontmatter. A later independent verifier can run `scripts/verify_quotes.py --slug S --write --verified-by verifier-agent`; `verified_by` must not equal `answered_by` for final high-stakes verification. A successful blocked resolution with `--request-id` records `blocking_request_ids` in stable de-duplicated order; source IDs support answers, while blocking request IDs explain why an answer cannot be grounded yet. Successful resolutions clear claim fields and append a structured log entry. `question_status.py --format json` exposes `claimed_by`/`claimed_at` and `blocking_request_ids` per question, and lint reports `in_progress` questions without claim fields (MEDIUM), stale claims (LOW), answered coverage-required questions with missing, blocked, or invalid coverage manifests (HIGH), missing grounding (HIGH), and same-agent quote verification (MEDIUM).

**Run controller state** (`runs/<run_id>/run-state.json`, surfaced in the status document's `run_controller` section): a PM run records its current state, allowed next states, candidate counts, coverage counts, budget state, budget overrides, failure count, recovery history, heartbeat timestamp, and final verdict. `workspace_status.py --run-id RUN_ID --format json` reads an exact run; without `--run-id`, status reports the newest active run or, when no active run exists, the newest terminal run. Active runs whose latest heartbeat/event/update exceeds `run.stale_run_threshold_hours` report `run_controller.stale: true`. Recovery is explicit: `run_controller.py adopt --if-stale-hours HOURS` transfers stale ownership, and `run_controller.py abandon --if-stale-hours HOURS --reason REASON` fails a stale active run with machine reason `stale_run_abandoned`. `run_report.py` additionally emits `official_source_evaluation` with the artifact verdict, `blocked_request_ids`, open source requests, candidate summary, coverage summary, source summary, and budget state for final PM handoff. This lets an orchestrator distinguish `in_progress`, `blocked_on_sources`, `no_ship`, and `failed` from one status poll without reading `events.jsonl`.

**Run budgets** (`research.yml` `run` block, surfaced in the status document's `run` section): `max_questions_per_run`, `max_source_requests_per_run`, `max_releases_per_run`, `max_discovery_results_per_run`, `max_academic_provider_requests_per_run`, `max_web_downloads_per_run`, and `max_manual_url_deliveries_per_run` bound one unattended pass; the academic-provider limit counts pre-transport arXiv/OpenAlex discovery reservations (including retries and errors), not acquisition calls. `max_web_downloads_per_run` inherits the manual URL limit when unset. `max_acquisition_downloads_per_run` and `max_github_archive_bytes_per_run` are derived from acquisition config so provider download and byte limits have one source of truth. `max_open_questions_total`, `max_intake_per_hour`, and `max_mcp_intake_batch_questions` bound externally supplied intake. With a selected `run_id`, `readiness.budget_state` is artifact-derived from the run window and legacy counter flags are reported as `runner_reported` with `counter_divergence` on disagreement. Defaults are generous but finite. Wall-clock and token budgets belong to the orchestrator, not the workspace. The canonical stop conditions for a loop are:

- `workspace_status.py --check-complete` exits `0` (`complete`), `3` (`blocked_on_sources`), or `4` (`attention_required`),
- `readiness.budget_state.should_stop` is true, with `stop_reasons` naming the exhausted budget.

A loop implementation needs only `workspace_status.py` output to decide continue/stop.

**Run reports** (`scripts/run_report.py`): the agent captures a baseline at run start (`run_report.py baseline --output baseline.json`) and finishes with `run_report.py --baseline baseline.json --format json`. For controller-managed runs, `run_report.py --run-id RUN_ID --format json` loads the baseline path from `runs/<run_id>/run-state.json` when `--baseline` is omitted and includes the run id, state transitions, candidate counts, coverage counts, budget state, and final verdict in a top-level `run_controller` block. The baseline artifact includes the full `question_status.py --format json` snapshot, currently open source requests, current normalized source IDs with `normalized_at`, and a generated timestamp. The report (also written to `runs/run-reports/run-<UTC timestamp>.md`) carries backlog counts before/after, every question touched with its status transition, source requests opened/fulfilled during the window, normalized sources with `normalized_at >= baseline.generated_at`, and the current lint summary. Older normalized records without `normalized_at` are reported separately as `sources_normalized_legacy_date_match` with a warning because their date-only `updated` value cannot prove they were generated during the run. Legacy unmodified `question_status.py --format json` baselines remain accepted for v1 compatibility. Reports previously generated under `docs/run-reports/` remain historical files; 0.5.1 writes new reports outside the trusted documentation tree.

## Copy-Pasteable Sequence

```bash
evidence-wiki doctor --format json
evidence-wiki contract
evidence-wiki init --profile workspace-init.yml
cd my-research-workspace
python3 scripts/doctor.py --format json
# ... deliver files into raw/ ...
python3 scripts/source_inventory.py --report
python3 scripts/normalize_sources.py
python3 scripts/intake_questions.py --from-file batch.yaml --format json
python3 scripts/workspace_status.py --format json
# ... research agent works the backlog (skills/research-run.md):
python3 scripts/run_report.py baseline --output /tmp/run-baseline.json
python3 scripts/run_controller.py start --run-id run-2026-06-29T010203Z --agent-id agent-a --format json
python3 scripts/question_claim.py claim --slug <slug> --agent-id agent-a --format json
python3 scripts/question_resolve.py answer --slug <slug> --agent-id agent-a --answer-page wiki/synthesis/example.md --source-id <source:id> --format json
python3 scripts/question_resolve.py answer --slug <high-stakes-slug> --agent-id agent-a --answer-page wiki/synthesis/example.md --source-id <source:id> --require-coverage --require-grounding --format json
# ... resolve per skills/research-answer.md, repeat within budgets ...
python3 scripts/run_report.py --baseline /tmp/run-baseline.json --agent-id agent-a --format json
python3 scripts/run_report.py --run-id run-2026-06-29T010203Z --agent-id agent-a --format json
python3 scripts/workspace_status.py --check-complete --format json
python3 scripts/workspace_status.py --run-id run-2026-06-29T010203Z --format json
python3 scripts/verify_quotes.py --slug <high-stakes-slug> --format json
python3 scripts/verify_quotes.py --slug <high-stakes-slug> --write --verified-by verifier-agent
python3 scripts/verify_citations.py --format json
python3 scripts/export_answers.py --format json
python3 scripts/publication_readiness.py --format json
python3 scripts/publication_readiness.py --format json bundle --run-id run-2026-06-29T010203Z
# Optional tool-native equivalent for status, query, intake, export, and source-request listing:
evidence-wiki serve-mcp --target .
```

## Guarantees

- All commands above are deterministic and, except initialization, inventory, normalization, and question intake, read-only.
- Question intake is all-or-nothing and idempotent: invalid batches write nothing, and re-submitted batches skip duplicates instead of overwriting pages.
- Profiles without a `handoff` block behave exactly as before; the block is optional and additive, and intake/export carry it through to results.
- Machine-readable artifacts carry explicit schema versions; breaking shape changes bump them.
- Under `--format json`, stdout carries exactly one JSON document; diagnostics go to stderr, and a fatal error leaves stdout empty.
- The MCP server is optional and read/append-only; the CLI scripts remain canonical.
- Nothing in this contract installs hooks, starts background processes, or fetches remote content.
