# Optional Codebase Analysis

Codebase analysis lets a research workspace cite repositories, source archives, or local implementation snapshots as source evidence. It is opt-in and artifact-based: scripts inventory repository evidence and normalize existing local adapter output, but they do not clone repositories, fetch network content, run adapters, install hooks, or start background sync.

## When To Enable

Enable `integrations.codebase_analysis` when the research question depends on:

- implementation availability or reproducibility;
- software architecture, module boundaries, or dependency evidence;
- repository comparison across papers, systems, or benchmarks;
- code-understanding evidence that should be cited like any other source.

Keep it disabled for projects that only need papers, web pages, datasets, or human notes.

## Configuration

Disabled default:

```yaml
integrations:
  codebase_analysis:
    enabled: false
    provider: none
    command: null
    output_dir: sources/code_wikis
    read_only: true
    install_hooks: false
    background_sync: false
    untrusted_input: null
```

Enabled example:

```yaml
raw:
  source_roots:
    - raw/links
    - raw/code
integrations:
  codebase_analysis:
    enabled: true
    provider: external-artifact
    command: null
    output_dir: sources/code_wikis
    read_only: true
    install_hooks: false
    background_sync: false
    untrusted_input: acknowledged
```

The output directory must be under `sources/`. Generated architecture output is source material, not maintained wiki content. Promote findings into `wiki/` only through normal source notes, claims, system pages, synthesis pages, or decision pages with `source_ids`.

`command` is a backward-compatible display-only field and should remain `null`.
No shipped product path interprets or executes it.

The code root `raw/code/` is an untrusted-input boundary. Set `untrusted_input: acknowledged` only after choosing an adapter safe for untrusted input; `scripts/lint.py` reports a LOW `codebase_untrusted_input` finding when enabled codebase analysis lacks that acknowledgement.

## Inventory Behavior

When enabled, `scripts/source_inventory.py` emits `kind:codebase_architecture` records for:

- GitHub repository URLs in raw link files;
- local repository directories under code roots such as `raw/code`;
- source archives such as `.zip`, `.tar.gz`, or `.tgz`.

Each record includes `metadata.codebase_source_type` and a generated `metadata.codebase_output_dir` under `sources/code_wikis/`. Local repository files are suppressed as separate raw records so the repository is treated as one evidence unit.

## Adapter Artifacts

A separately authorized acquisition worker may produce an inert artifact and
deposit it under the record's `metadata.codebase_output_dir`. The research
product only reads the deposited files: it does not clone or unpack a
repository, execute an adapter, load repository plugins, install hooks, or
start background work. The normalizer looks for files such as:

- `context.json`
- `extract.json`
- `summary.json`
- `context.md`
- `extract-summary.md`
- `summary.md`

Every publication-grade deposit includes `artifact-manifest.json`. The manifest
binds the expected source ID to a bounded file list with byte counts and SHA-256
checksums. It also records a structured `invocation.argv` list and explicitly
states `executed_by: external_worker`, `plugins_enabled: false`,
`hooks_enabled: false`, and `network_access: false`. These are retained,
self-asserted producer provenance; they do not turn artifact metadata into
repository identity evidence.

Example manifest:

```json
{
  "schema_version": "1",
  "artifact_kind": "codebase_evidence",
  "source_id": "codebase:example-0123456789",
  "generated_at": "2026-07-11T00:00:00Z",
  "producer": {"name": "authorized-worker", "version": "1.0"},
  "invocation": {
    "argv": ["external-analyzer", "analyze", "--input", "snapshot.zip"],
    "executed_by": "external_worker",
    "plugins_enabled": false,
    "hooks_enabled": false,
    "network_access": false
  },
  "files": [
    {"path": "context.json", "size_bytes": 123, "sha256": "sha256:<64 lowercase hex>"}
  ]
}
```

Malformed manifests, checksum drift, hidden/executable files, symlinks, more
than 128 supported files, more than 512 filesystem entries, or more than 16 MiB
of deposited artifacts remain invalid stub evidence. Code archives larger than
64 MiB and local snapshots with more than 10,000 files are review-required at
inventory time.

## External Producer Example (Outside Product Scope)

The following `agent-wiki-cli` / `llm-wiki` commands are examples for a
separately authorized external producer. They are not evidence-wiki commands,
are not invoked by any shipped script, and do not advertise a revision-bound
adapter execution capability in this product.

The command shapes below were checked against `agent-wiki-cli` / `llm-wiki` 6.2.0,
the release that matches the pinned `llm-wiki-engine` validator.

```bash
llm-wiki extract --src-dir raw/code/example --summary --read-only --output sources/code_wikis/<safe-source-id>/extract.json
llm-wiki context --src-dir raw/code/example --budget 12000 --format json --focus all --read-only --output sources/code_wikis/<safe-source-id>/context.json
```

For the `qualified_context_packet/v1` profile below, the same `context` command
with `--format packet` emits the canonical packet to deliver as `packet.json`:

```bash
llm-wiki context --src-dir raw/code/example --budget 12000 --format packet --focus all --read-only --output sources/code_wikis/<safe-source-id>/packet.json
```

`extract` always emits JSON and does not accept `--format`. Prefer its explicit
`--output` option over shell redirection so the same command shape works on
Linux and macOS.

An external producer may use `llm-wiki bootstrap` when a generated architecture
wiki is useful, but must write it to the generated source directory, not to the
maintained `wiki/`:

```bash
llm-wiki bootstrap --src-dir raw/code/example --wiki-dir sources/code_wikis/<safe-source-id>/wiki --depth full --format json --source-adapter
```

`bootstrap` uses `--wiki-dir`, not `--out-dir`. `--source-adapter` keeps its
writes inside that generated wiki directory instead of updating agent
instruction files elsewhere in the workspace.

The external producer must not install hooks, auto-add generated files,
auto-commit, load project plugins, or run background sync.

## Normalization

`scripts/normalize_sources.py` reads local artifacts and writes normalized records under `sources/normalized/`:

- validated artifact found: `extraction_method: codebase_context`, `fetch_status: artifact_recorded`, `codebase_intake_status: validated`, and checksum-bound `codebase_artifact_paths` list the local files read;
- legacy artifact without a manifest: retained as `codebase_intake_status: legacy_unbound` and reported by lint; it is not publication-grade provenance;
- artifact missing: `extraction_method: codebase_stub`, `status: stubbed`, and `parse_warnings` explains where output should be saved.

The generated normalized source can then be cited from a maintained source note,
claim, synthesis, or decision through its `source_id`. Keep navigation explicit
in both directions:

1. the source note links to the normalized record;
2. every maintained claim, synthesis, or decision links to the source note;
3. the source note links back to each maintained interpretation.

Query JSON exposes the computed relationship as
`evidence_links.normalized_paths`, `evidence_links.maintained_paths`, and
`evidence_links.backlinks`. Lint reports `codebase_evidence_link_missing` when a
validated artifact lacks either navigation direction.

## Qualified Context Packet Intake

Select the optional `qualified_context_packet/v1` profile using
`integrations.codebase_analysis.intake_profile` or a manifest record's
`metadata.codebase_intake_profile`. A configured profile cannot be removed by
an external normalizer. Unknown or conflicting profiles refuse intake.

The delivery manifest retains the format above and adds `intake_profile` and
`packet_path`, naming a declared original JSON packet. Declare every delivered
file's exact `size_bytes` and SHA-256. The receiver captures one bounded
directory generation before parsing, rejects links and undeclared members,
and checks original canonical packet bytes with the published `llm-wiki-engine`
package, pinned to exactly 6.2.0, whose standard-library-only validator runs
offline. The package must be installed in the interpreter that runs the workspace
scripts, as ordinary files: symbolic links, such as those of a symlink-mode
installer, are accepted, but a zipped installation cannot be checked and is
refused. Before the validator is imported, the `llm_wiki_engine` package that the
interpreter would import must be the directory named by the installed
distribution's own RECORD, every importable file in it must have a RECORD hash, and
every package file that RECORD lists must still have its recorded hash and size; a
copy found earlier on the import path, an unrecorded or unhashed module, or an
installed file changed after installation is refused although the metadata still
reports 6.2.0. The files verified when the validator is first imported stay bound
to the running process: if the installed files change afterwards, even through a
consistent reinstall of the same version, validation refuses until the process is
restarted. These checks detect accidental shadowing and edited installations; they
cannot detect a copy that ships matching forged distribution records, code changed
in memory or through import hooks, bytecode caches that differ from the recorded
sources, or a file changed between a check and an import that follows it,
including a module the validator imports lazily during that validation. If another
component imported the engine before the first check and its files were replaced
in between, the first check binds the bytes on disk, not the bytes that component
loaded. A refusal names its cause, such as an import failure unrelated to the
package files or an unreadable file, and its remedy.
When the package is missing, a different version is installed, or the imported code
is not the recorded code, `normalize`
refuses with `PACKET_VALIDATOR_UNAVAILABLE` and writes no metadata, and
verification, lint and policy checks report `packet_validator_missing`,
`packet_validator_version_mismatch` or `packet_validator_code_mismatch`; the
condition is never recorded as an invalid packet, and the remediation is to install
`llm-wiki-engine==6.2.0` in that interpreter, removing any other copy or
reinstalling with `--force-reinstall` when the code does not match. Packet and
execution-evidence checks report these unprefixed reasons; evidence snapshot export
and verification report the same conditions as `snapshot_packet_validator_missing`,
`snapshot_packet_validator_version_mismatch` and
`snapshot_packet_validator_code_mismatch`. `scripts/doctor.py` reports each condition
as a required failure. Native packet schemas v1 and v2 are supported,
including implementation-evidence and ordinary-maintenance qualifications.
Existing packets remain subject to their original qualifications; pending
maintenance review does not establish human approval or live reconciliation.
Unsupported native packet schemas return `unsupported-context-packet`.
Validation reports identify their validator generation. After upgrading workspace
scripts, rebuild normalized qualification metadata from the retained original
deliveries before reusing it; earlier reports remain tied to their captured
generation. Evidence snapshots that record an earlier generation are refused
with `snapshot_packet_validator_superseded` and must be exported again; see the
evidence snapshot guide.
The limit is 128 declared files, 512 directory entries, 64 levels, and 16 MiB
including the manifest; the native validator applies its tighter packet bounds.

`evidence-wiki normalize profiles --target .` reports supported profiles.
`evidence-wiki normalize packet --target . --source-id <id>` checks a delivery
without writing normalized files or running a producer, plugin, hook, or network
request. Exit 1 means invalid evidence or an unsatisfied policy.

Normalized `qualified_context` contains the native packet identity, original
path and digest, delivery provenance, native validation, and all producer
qualifications. An opaque Markdown response body is omitted from the rendering and each
omission is identified by a JSON pointer; the referenced original retains it.
Availability, freshness, bounds, truncation, coverage, ambiguity, unresolved
targets, and per-concept comparisons retain their original meanings. Stale,
absent, and bounded packets can be structurally valid.

Delivery hashes and native consistency do not authenticate a worker or prove
current source state. Host reconciliation is explicitly unevaluated. Setting
`integrations.codebase_analysis.require_live_reconciliation: true` therefore
refuses policy eligibility. Normalization verification, lint, and required
coverage recheck the originals for both native and external normalized records.
Changing bytes or a normalized qualification requires a new matching intake;
rewriting an outer checksum cannot repair an invalid native packet.

## Product Scope

EvidenceWiki neither clones repositories nor launches `python-wiki-llm` or
another adapter. Adding product-side cloning, archive extraction, subprocess
adapters, plugin loading, hook installation, or revision-bound execution would
expand the product's trust boundary and requires explicit design, security, and
cross-platform review.
