# Workspace Initialization

Use the installed `evidence-wiki init` command to create a configured research workspace from the reusable starter. The command copies starter files, preserves `workspace-system.yml`, personalizes `research.yml`, renders a project-specific `index.md` and `log.md`, optionally applies a domain pack, and writes an init report for profile-driven setup. From a source checkout, the same initializer is available as `scripts/init_research_workspace.py`.

The initializer does not fetch network resources, install git hooks, initialize git, copy pilot data, or move raw sources.

No API credentials are required for initialization. Before running an external
integration, use `evidence-wiki env check` to inspect selected requirements and
`evidence-wiki env run --prompt -- ...` to supply missing values through hidden
terminal input. See [environment setup](environment-setup.md) for service
selection and per-command credential handling.

## CLI Usage

Create a generic workspace from explicit flags:

```bash
evidence-wiki init \
  --target ../my-research-workspace \
  --project-name my-research-workspace \
  --project-description "Research workspace for a specific topic" \
  --owner-goal "Build a source-grounded knowledge base for decisions"
```

Create a workspace with a reusable domain pack:

Inspect available guidance first with `evidence-wiki pack list` and
`evidence-wiki pack show bundled:llm-research`. [Pack selection](pack-selection.md)
also covers local catalogs and requirement-based fit decisions. The initializer
continues to accept a bundled name or an explicit filesystem path; catalog
registration does not install a pack or authorize providers.

```bash
evidence-wiki init \
  --target ../llm-research-workspace \
  --project-name llm-research-workspace \
  --project-description "Research workspace for LLM research systems" \
  --domain-pack llm-research
```

Explicitly enable provider allow-lists at creation time with repeatable,
phase-specific flags:

```bash
evidence-wiki deploy \
  --target ../science-workspace \
  --project-name science-workspace \
  --project-description "Provider-backed scientific literature review" \
  --domain-pack general-science \
  --discovery-provider arxiv \
  --discovery-provider openalex \
  --acquisition-provider arxiv \
  --acquisition-provider openalex \
  --dry-run
```

Supplying at least one flag for a phase is an explicit authorization: it sets
that phase to `enabled: true` and replaces the corresponding provider list from
the profile or starter. Without the flags, provider configuration is unchanged.
The initializer records policy only and performs no network I/O. Providers with
additional configuration, notably general `search` and allow-listed `web`
capture, must be configured in a complete setup profile.

Preview without writing files:

```bash
evidence-wiki init \
  --target ../init-smoke \
  --project-name init-smoke \
  --project-description "Smoke-test research workspace" \
  --dry-run
```

The target must be empty unless `--force` is supplied. With `--force`, the script overwrites starter-managed files but does not delete unrelated target files.

## Setup Profile Input

Agents can pass a YAML or JSON setup profile with `--profile`. Explicit CLI flags override profile values. The schema is documented in `docs/workspace-init-profile.md`.

`--target` and `--profile` are trusted operator inputs. The initializer may read
the profile and create or overwrite starter-managed files under the effective
target, so do not run it against a profile or target path prepared by an
untrusted party. For parent-agent or batch workflows, place the reviewed profile
and intended workspace under one directory and pass `--scope-root PATH`; the
initializer then refuses to read a profile or write a target outside that root.
Use `--dry-run` with the same `--scope-root` to review the resolved paths before
file writes.

Profiles are validated before dry-run output or file writes. The canonical document root is `workspace_init`, and the current schema version is `"0.1"`.
A minimal no-domain-pack profile records the reviewed setup decisions:

```yaml
workspace_init:
  schema_version: "0.1"
  target_path: ../my-research-workspace
  project:
    name: my-research-workspace
    description: Research workspace for a specific topic.
    owner_goal: Build a source-grounded knowledge base for decisions.
    language: en
  domain_guidance:
    mode: none
    rationale: Generic starter taxonomy is sufficient for the first setup pass.
  domain_pack:
    enabled: false
  raw:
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
    codebase_analysis:
      enabled: false
      provider: none
      command: null
      output_dir: sources/code_wikis
      read_only: true
      install_hooks: false
      background_sync: false
      untrusted_input: null
    acquisition:
      enabled: false
      providers: []
      target_root: raw/papers
      max_downloads_per_run: 10
      require_license_check: true
    discovery:
      enabled: false
      providers: []
      candidate_store_path: sources/discovery/candidates.jsonl
  assumptions:
    - Generic wiki taxonomy is sufficient for the first setup pass.
  skipped_decisions:
    - No network fetching during initialization.
```

When a setup profile is used, the created workspace includes
`docs/workspace-init-report.md` by default. The report summarizes questions
asked, inferred answers, domain guidance, source roots, supplied sources,
output formats, claim strictness, integrations, validation commands and
results, assumptions, skipped decisions, and next actions. If a selected domain
pack declares `domain_pack.recommended_discovery` or
`domain_pack.recommended_acquisition`, the report names those providers while
both phases remain disabled unless the profile or explicit CLI provider flags
enable them. Set `init_report.path` in the profile to choose a different
workspace-relative report path.

Preview a profile before writing files:

```bash
evidence-wiki init \
  --profile /path/to/workspace-init.yml \
  --scope-root /path/to/reviewed-root \
  --dry-run
```

To apply a reusable domain pack from a profile, set `domain_guidance.mode: domain_pack` and select exactly one of `domain_pack.name` or `domain_pack.path`. You may also override the selected pack explicitly with `--domain-pack`.

When no reusable pack matches, set `domain_guidance.mode: project_local` and include extraction targets, source priorities, claim types, output scaffolds, and filing rules in the setup profile. The initializer renders the guidance into the created workspace, defaulting to `docs/project-domain-guidance.md`.
See `docs/domain-guidance-generator.md` for the workflow and promotion rules.

When repositories are research evidence, set
`integrations.codebase_analysis.enabled: true`, name a provider, keep
`output_dir` under `sources/`, and add code roots such as `raw/code` to
`raw.source_roots`. Also set `untrusted_input: acknowledged` after choosing an
adapter safe for untrusted input. The initializer creates the generated output
directory and records the adapter command, but it never executes
codebase-analysis commands, clones repositories, installs hooks, or starts
background sync.

When source discovery is explicitly enabled, set
`integrations.discovery.enabled: true`, provide at least one concrete provider
(`arxiv`, `openalex`, `github`, `search`, or `standards`), and keep
`candidate_store_path` as a `.jsonl` file below `sources/`. A `search` provider
also requires a reviewed fixture, command, or HTTP backend. Legacy `legal`,
`authors`, and `companions` values remain parseable for one compatibility
release but do not authorize network I/O.

When source acquisition is explicitly enabled, set
`integrations.acquisition.enabled: true`, list supported providers (`arxiv`,
`openalex`, `github`, or `web`), and keep target roots under `raw/`. The `web`
provider additionally requires a non-empty reviewed domain allow-list. The
initializer validates and records these blocks; it does not fetch network
resources. Hook, auto-fetch, auto-commit, auto-add, and background-sync keys are
rejected.

Supported top-level profile config sections are merged into `research.yml`:

- `raw`
- `sources`
- `wiki`
- `taxonomy`
- `ingest`
- `run`
- `lint`
- `outputs`
- `integrations`
- `computation`
- `strict_evidence`
- `evidence_trust`
- `orchestration`

The same sections may also be nested under `research_yml`. Dictionary values
are deep-merged; list values replace the earlier list. Precedence is starter,
domain-pack overlay, direct profile sections, nested `research_yml` sections,
then explicit provider CLI flags. Final project identity comes from its
dedicated profile fields and CLI options.

The `research_yml` container must be a mapping when present; omit it or use
`{}` for no nested overrides. Unsupported section names, non-string keys, and
non-mapping section values are refused before workspace writes. This also
refuses `research_yml: null`, `false`, or `[]`; these values are not empty
override mappings. Use the top-level `project` mapping for project identity.
Fields within each supported section retain that section's own validation.

To delegate acquisition, add this fragment to a complete profile:

```yaml
workspace_init:
  research_yml:
    orchestration:
      acquisition: delegated
      acquirer_agent_id: evidence-host
      max_attempts_per_request: 2
    integrations:
      acquisition:
        enabled: false
        providers: []
```

The same declaration can be placed directly at `workspace_init.orchestration`.
The initializer validates the effective acquirer, attempts limit, and provider
configuration in both preview and creation. An active acquisition provider,
including one selected with `--acquisition-provider`, conflicts with delegation
and refuses before target creation. A valid disabled provider list may remain
stored, but an empty list makes a delegated profile's intent clear. Switching
an inherited delegated configuration to providers must not leave delegated-only
fields behind; incompatible merged settings refuse instead of deleting fields.

Preview and the generated initialization report show the effective acquisition
mode, acquirer, and delegated attempts limit. The declaration does not contact
the host or grant network access. Drive a delegated workspace through the
external start/next/submit protocol described in [orchestration](orchestration.md).

Tooling upgrades preserve `research.yml` and cannot recover choices omitted by
an older initializer. Use a reviewed profile for a new workspace; do not apply
an implicit YAML repair to an existing frozen setup transaction.

## Domain Packs

`--domain-pack llm-research` resolves to `domain-packs/llm-research/` beside the starter repository. A filesystem path may also be supplied.

When a domain pack is requested, the script:

1. copies the pack to `domain-packs/<pack-name>/` inside the new workspace,
2. deep-merges `research.overlay.yml` into `research.yml`,
3. rewrites known domain-pack document paths so they are workspace-relative,
4. keeps explicit CLI and profile project identity values as the final source
   of truth,
5. surfaces any `domain_pack.recommended_discovery` and
   `domain_pack.recommended_acquisition` IDs in the init report without enabling
   either phase, and
6. records pack-owned configuration and file provenance in
   `domain-packs/.evidence-wiki-state.yml` for later refreshes.

The lifecycle state records only configuration whose last writer was the pack.
Project personalization, profile overrides, and CLI overrides remain local and
unowned even when their values happen to equal pack values. It also records the
pre-pack fallback for each owned configuration unit so a later pack revision can
retire a key without guessing what belonged to the workspace. State and pack
artifacts are written with the same restrictive permissions as other generated
workspace metadata.

If no domain pack is requested, no domain-pack directory is created.

## Created Workspace

The generated workspace includes:

- `workspace-system.yml` starter metadata,
- personalized `research.yml`,
- project-specific `index.md` and `log.md`,
- `docs/workspace-init-report.md` when created from a setup profile,
- `AGENTS.md` and `CLAUDE.md`,
- reusable docs, scripts, and skills,
- configured raw roots, source directories, wiki directories, and output directory.
- configured codebase-analysis output directory under `sources/` when enabled.
- configured acquisition target root under `raw/` when acquisition is
  explicitly enabled.

Init-generated workspace metadata and content files are written with restrictive
permissions on POSIX-style systems: generated files such as `research.yml`,
`index.md`, `log.md`, seeded question pages, project-local guidance, and init
reports use owner-only file modes, and workspace-created directories use
owner-only directory modes.

Concurrency contract: init and upgrade assume one trusted writer per target
workspace. Pack adoption and pack refresh use the same constraint. The
validate-before-write checks are containment guards, not multi-writer
transaction boundaries, so do not run init or upgrade while another process
mutates the same target; do not run a write-mode pack command concurrently
either. Runtime mutation scripts use the shared
`_workspace_locks.py` helper for question claims, question resolution, discovery
candidate writes, run-controller state updates, query-index builds, terminal-run
archival, and log appends. Native `fcntl` or `msvcrt` advisory locks provide the
reported multi-process safety guarantee. The ownership-token exclusive-create
fallback still coordinates writers on filesystems with atomic exclusive creation,
but its owner-death and stale-lock recovery are explicitly best effort rather than
reported as a native-lock guarantee. Before it removes a stale fallback lock, it
requires a bounded renewal grace period plus repeated matching ownership-token and
timestamp observations. The helper refuses mutation with
`LOCK_UNAVAILABLE` if no lock can be established. `EVIDENCE_WIKI_SINGLE_WRITER=1`
is reserved for operator-controlled single-writer development runs on filesystems
where no lock primitive is available. Its scope is exactly that condition: it does
not suppress a refusal that reports contention, because a live peer holding the
lock is the concurrent mutation the helper exists to prevent, not a missing
backend.

After creation, run smoke validation from the new workspace root:

```bash
python3 scripts/smoke_validate_workspace.py --format text
```

Smoke validation checks the initialized workspace structure, starter metadata,
configured directories, setup log, domain-pack paths, enabled codebase analysis
output directory, and acquisition safety settings. It should pass before
inventory, normalization, or broader lint checks run.

Then run the broader workspace checks:

```bash
python3 scripts/source_inventory.py --report
python3 scripts/normalize_sources.py --all --dry-run
python3 scripts/lint.py --format text
```

Inventory writes `sources/manifest.jsonl`, which normalization needs even in
dry-run mode. To preview inventory alone without writing that manifest, use
`python3 scripts/source_inventory.py --dry-run --report`; its output cannot
replace a written manifest for normalization.

These are setup and early health gates. After the workspace has completed an initial source cycle and is being considered for sustained use, evaluate it with `docs/production-readiness-checklist.md`.

If validation results were `pending` in the generated init report, update the report after running these checks so maintainers can review setup evidence without reading the initialization conversation.

## Upgrading An Existing Workspace

`init` copies the starter scripts into the workspace as a snapshot, so a
workspace does not automatically receive later fixes to the reusable tooling.
After upgrading the installed `evidence-wiki` package (or pulling a newer
starter), refresh a workspace's tooling with `upgrade`:

```bash
evidence-wiki upgrade --target ../my-research-workspace --dry-run   # preview changes
evidence-wiki upgrade --target ../my-research-workspace             # apply
```

`upgrade` refreshes only starter-managed paths; it does not refresh a domain
pack. By default it refreshes
`scripts/`; pass `--include skills` or `--include docs` to also refresh those
reusable directories. Optional `skills/` and `docs/` files are user-editable:
when an overlapping optional file has local edits, upgrade refuses unless
`--force-optional` is set. Forced optional replacements preserve the displaced
file under `.replaced/<path>` and refuse if that backup path already exists. It
may update `workspace-system.yml`, uses `.locks/`, and conditionally appends one
`upgrade` entry to `log.md` when write mode applies material changes. It
preserves all prior log history, `research.yml`, `raw/`, `sources/`, `wiki/`,
`index.md`, and other user data. `--dry-run` writes nothing, including lock,
backup, metadata, and log artifacts.

`upgrade` also removes starter scripts that the current starter no longer
ships. Their names, with the SHA-256 digest of every version that this project
released or published on its default branch, are listed in `scripts/_retired_scripts.py`; any other file in `scripts/` is left
alone. A listed file is removed only when its bytes match one of those
versions, after every managed write, and the preview lists it as
`would remove retired script`. A listed path that was edited locally, or that
is a symbolic link, a directory, a hard-linked file or another non-regular
file, is never deleted or followed: both write mode and `--dry-run` refuse with exit code `2` and
`UPGRADE_RETIRED_SCRIPT_CONFLICT`, naming each path and the reason, before
anything is written. Move the named path out of `scripts/`, keeping a copy if
you need its contents, then rerun the upgrade. The upgrade keeps no backup of a
removed script, because its bytes are exactly a version this project released or
published on its default branch. The `log.md` entry counts only the scripts the
run removed. A removal interrupted part-way leaves the remaining retired scripts
in place; rerunning the upgrade removes them. A file swapped in under a listed
name in the instant between its last check and its removal can still be
removed; the upgrade lock keeps cooperating writers out of that window.

Filesystem write failures return exit code `2` with `UPGRADE_WRITE_FAILED`, a
bounded remediation on stderr, and no Python traceback. The failing temporary
file is removed; restore write access or free space, preview with `--dry-run`,
and retry.

An orchestration session with a pending work order was issued against the
scripts and metadata the upgrade would replace, and replacing them strands it.
Both write mode and `--dry-run` therefore refuse with exit code `2` and
`UPGRADE_PENDING_ORDER`, naming each blocking session, its pending action id,
phase, and the request ids the order scopes; an unreadable `session.json`
blocks for the same reason, because the upgrade cannot prove nothing is
pending. Complete or fail the order through the driver, or preserve the session
for audit and start a fresh one after upgrading. Dry run reads sessions without
taking any lock. Write mode takes the upgrade lock, then every session lock, and
holds them all until the upgrade finishes; a session whose lock is held by a
live driver is reported as `driver_active` and refused the same way. A driver
that starts while the upgrade lock is held refuses on its own side with
`ORCHESTRATION_UPGRADE_IN_PROGRESS`, so an order cannot become pending between
the preflight and the replacement.

If an MCP server is running for the workspace, restart any active MCP server
subprocesses after upgrade completes. The upgrade refreshes scripts on disk, but
already running Python processes keep their loaded server code, direct imports,
and module-global caches until they are restarted.

The reported `starter_version` identifies reusable starter content, while
`schema_version` identifies the shape of `workspace-system.yml`. The installed
package version is reported separately by `evidence-wiki --version` and
`Workspace.versions()`. Matching version values do not prove deployed script
identity; inspect the refreshed files or compare content digests when that
identity matters.

Run it from a clean version-control state so the refreshed files are easy to
review.

## Adopting And Refreshing A Domain Pack

Domain-pack maintenance is explicit and separate from starter `upgrade`. A
workspace initialized by a lifecycle-aware package can preview and apply a new
revision of its installed pack by name or filesystem path:

```bash
evidence-wiki pack refresh \
  --target ../my-research-workspace \
  --path llm-research \
  --dry-run
evidence-wiki pack refresh \
  --target ../my-research-workspace \
  --path llm-research
```

Refresh validates the candidate before mutation, requires the same pack name
and a compatible `research.yml` contract, and compares content digests rather
than ordering version strings. It reconciles pack-owned configuration and
files with a three-way merge. Local-only configuration and untracked extra
files are preserved. A locally changed value or file conflicts only when the
incoming pack changed the same ownership unit differently; without an explicit
resolution, any true conflict produces zero writes.

When refresh changes `research.yml`, round-trip YAML handling preserves
operator comments, key order, quoting, and the optional commented footer. Pack
reconciliation does not rewrite project identity, unrelated configuration,
`raw/`, `sources/`, `wiki/`, or `index.md`.

Conflict targets reported by text and JSON output have one of these forms:

```text
config:/rfc/6901/path
file:pack-relative/path
```

Resolve each reported target deliberately on a later run. `--keep-local
TARGET` preserves the workspace value or file and releases pack ownership;
`--accept-pack TARGET` applies the incoming pack revision and retains the
displaced workspace state in the transaction backup. Both flags are repeatable.
Unknown, duplicate, or contradictory resolutions are refused; there is no
global force option. This includes directory-to-file collisions: untracked
files are never displaced implicitly, and explicit acceptance retains each one
in the transaction backup.

Workspaces created before lifecycle state was introduced report
`legacy_untracked`, and refresh refuses with a bounded instruction to adopt the
installed pack first:

```bash
evidence-wiki pack adopt --target ../legacy-workspace --dry-run
evidence-wiki pack adopt --target ../legacy-workspace
```

Adoption validates that the installed pack tree and `research.yml` agree on
pack name, version, and contract, then writes provenance state without changing
pack files or configuration. Project identity is never inferred as pack-owned.
When a legacy workspace differs from its installed overlay, adoption refuses
until the operator reviews the differences and repeats it with
`--accept-local-overrides`; those differences remain local and unowned.

Dry-run adoption and refresh perform validation and planning without locks,
directories, state, backup, or log writes. Write mode serializes refreshes with
`.locks/domain-pack-refresh.lock`, records recovery information before replacing
files, and retains prior state under
`.replaced/domain-packs/<transaction-id>/`. A successful adoption or material
refresh appends exactly one audit entry; a no-op or dry-run appends none. If a
process is interrupted, doctor and dry-run report the incomplete transaction
without changing it, while the next write-mode pack command restores the old
state before replanning.

Workspace status reports lifecycle consistency, not upstream freshness:
`domain_pack.state: current` means the tracked installation is internally
consistent. It does not mean that the installed pack is the latest revision.
Use an explicit refresh path when you want to compare with a candidate.

## Cross-Platform Installation Check

Use an isolated virtual environment for each installation check. Install the
wheel you intend to validate instead of importing from a source checkout, so
the check exercises the packaged CLI and starter files. Replace the example
wheel name below with the built artifact's filename and calculate its SHA-256
before installation so the tested artifact can be identified later.

For every platform:

- use Python 3.14 or newer and record the exact Python, OS, architecture, shell,
  and filesystem details;
- keep the wheel, virtual environment, and target outside the repository and
  outside cloud-synchronized or protected system directories;
- quote every path containing spaces or Unicode and use a target such as
  `Research Workspaces/Café Heat` to exercise both;
- use `/` in Markdown links and workspace-relative YAML values, even when the
  shell accepts `\`;
- preserve exact on-disk capitalization, use NFC when creating new Unicode
  names, and never create paths that differ only by case or Unicode
  normalization;
- invoke the virtual environment's executable directly. Activation is optional
  and must not be required for a passing lane.

### Ubuntu

Record `/etc/os-release`, `uname -m`, the shell version, filesystem type, and
whether the target filesystem is case-sensitive. Then run:

```bash
WHEEL="/absolute/path/evidence_wiki-X.Y.Z-py3-none-any.whl"
TARGET="$HOME/Research Workspaces/Café Heat"
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps "$WHEEL"
.venv/bin/python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$WHEEL"
.venv/bin/evidence-wiki --help
.venv/bin/evidence-wiki init --target "$TARGET" --project-name cafe-heat --project-description "Unicode and spaced-path rehearsal"
.venv/bin/python "$TARGET/scripts/smoke_validate_workspace.py" --project-root "$TARGET" --format text
```

### macOS

Record `sw_vers`, `uname -m`, the shell version, volume format, and its actual
case-sensitivity setting. Do not infer case sensitivity from the `APFS` label.
Use the framework, Homebrew, or other reviewed Python installation selected for
the lane, then run:

```bash
WHEEL="/absolute/path/evidence_wiki-X.Y.Z-py3-none-any.whl"
TARGET="$HOME/Research Workspaces/Café Heat"
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps "$WHEEL"
.venv/bin/python -c 'import hashlib, pathlib, sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' "$WHEEL"
.venv/bin/evidence-wiki --help
.venv/bin/evidence-wiki init --target "$TARGET" --project-name cafe-heat --project-description "Unicode and spaced-path rehearsal"
.venv/bin/python "$TARGET/scripts/smoke_validate_workspace.py" --project-root "$TARGET" --format text
```

After initialization, follow the plain-Markdown, Obsidian, and Dataview checks
in [Obsidian Dataview Guidance](obsidian-dataview.md) and the manual template
checks in [Obsidian Page Templates](obsidian-templates.md). When the results
matter for a handoff, retain commands, failures, remediation, retest results,
artifact hashes, and screenshots in `log.md` or under `wiki/outputs/`.
