# Contributing

Thank you for helping improve EvidenceWiki. The project is intended to stay
reusable across research domains, so changes should be focused and
documented from the perspective of workspace users.

## Forks and contributions

You are welcome to fork EvidenceWiki, experiment with it, and adapt it to your
own research workflows. At this time, the maintainers are not actively seeking
additional contributors or organizing an active contributor program. If you
choose to propose a change, please use a fork and follow the guidance below;
contributions may be reviewed as maintainer time permits.

## Local setup

EvidenceWiki supports Python 3.14 and newer on Linux and macOS; native Windows
is not supported. Create a virtual environment and install the development
dependencies:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

## Repository boundaries

- Keep reusable starter behavior in `workspace-template/`.
- `workspace-template/scripts/` is the source of truth for workspace tooling.
  Worked examples vendor the scripts so that they behave like real workspaces.
  After changing a starter script, synchronize those copies:

  ```bash
  .venv/bin/python tools/sync_vendored_scripts.py
  .venv/bin/python tools/sync_vendored_scripts.py --check
  ```

  Some starter scripts also ship as the `evidence-wiki-core` distribution, which
  `tools/core-distribution/module-map.json` lists with its public modules. After
  changing one of those scripts or their imports, check that the distribution can
  still be generated:

  ```bash
  .venv/bin/python tools/build_core.py --check
  ```

  `--outdir DIR` builds its wheel and source archive. The list of shipped scripts
  in `src/evidence_wiki/_core_source.py` must match the module map. Hand-written
  files of the distribution's package are in `tools/core-distribution/package/`.

  After adding, renaming or removing a starter script, also regenerate the record
  of every script version that shipped, which `evidence-wiki upgrade` uses to remove
  retired scripts. It reads the complete git history, so it needs a full clone:

  ```bash
  .venv/bin/python tools/sync_retired_scripts.py
  .venv/bin/python tools/sync_retired_scripts.py --check
  ```

- Keep domain-specific reusable guidance in `domain-packs/`.
- Do not copy project-specific wiki content into the reusable starter.
- Preserve raw source evidence and keep redistribution permissions explicit.

## Development rules

- Treat `research.yml` as the public workspace contract. Scripts should read
  configured paths, page types, statuses, and integration settings rather than
  hardcoding them.
- Keep generated codebase-analysis output under `sources/`, not maintained
  `wiki/` pages.
- Do not add hooks, automatic commits, background synchronization, or network
  fetching as defaults.
- Preserve compatibility with Python 3.14+ on Linux and macOS. Keep the native
  Windows refusal ahead of any effect at every entry point; a new workspace
  script must reach it through its top-level imports.
- Avoid broad refactors while implementing a focused change.

## Local pre-PR gate

The local gate runs clean tracked Git snapshots with pinned interpreters. Linux
uses native ARM64 Docker on Apple Silicon; macOS runs natively with explicitly
selected Python executables. Linux x64 and ARM64 share the full functional-suite
obligation, while both architectures must run the same native probe selection.
Machine identities are retained separately.

Run each required profile into a new directory outside the checkout:

```bash
.venv/bin/python tools/local_ci.py run --profile linux-3.14 --output /tmp/ci-results/linux-3.14
.venv/bin/python tools/local_ci.py run --profile linux-native --output /tmp/ci-results/linux-native
.venv/bin/python tools/local_ci.py run --profile packages --output /tmp/ci-results/packages
.venv/bin/python tools/local_ci.py run --profile macos-3.14 --python /absolute/path/to/python3.14 --output /tmp/ci-results/macos-3.14
```

The interpreters must match the policy's exact patch versions. Profiles execute
serially, retain failed attempts, and preserve the existing process and journey
limits. A failed or partial full suite cannot be sealed. The package profile
builds both distributions and completes each independent installed journey.
Its build tools use upgraded pip; each installed provider is created in the
validator's separate fresh environment, preserving the installed-code origin.
Signing material is never mounted into a candidate container.

After all profiles pass, seal the originals with an owner-held Ed25519 key
outside both the repository and evidence tree. The repository owner enrolls its
public key in the Actions variable `LOCAL_CI_PUBLIC_KEY`.

```bash
.venv/bin/python tools/local_ci.py seal --evidence /tmp/ci-results --repo Denissvgn/evidence-wiki --base <exact-main-commit> --producer <host-id> --key /absolute/private/key --output /tmp/local-ci-receipt.json
.venv/bin/python tools/local_ci.py publish --repo Denissvgn/evidence-wiki --receipt /tmp/local-ci-receipt.json --signature /tmp/local-ci-receipt.json.sig
```

Publishing a receipt does not push a branch. Pushes still require owner
authorization. The default-branch verifier authenticates the exact commit, Git
tree, base and policy, then publishes `local-pre-pr` for that candidate. Reuse
requires those identities to remain unchanged; a different base or policy needs
new applicable evidence. Detailed evidence remains local under the owner's
retention policy, and the hosted verifier retains the signed receipt summary.

The migration uses `LOCAL_CI_ENABLED=true` only after the trusted verifier is
present on the default branch and a complete signed local result has passed.
Require `Required CI` in branch protection and keep the branch up to date with
main. With local mode enabled, PR Actions retain a native Linux x64 probe, the
small authenticated-results verifier and the `Core distribution` job. The full
hosted fallback remains active before activation and on main. Release
qualification retains its complete release/manual checks instead of duplicating
them on every PR.

A draft PR cannot be merged, so its pushes run no hosted CI job. Marking it
ready for review runs the selected policy on its head, and every later push runs
it again; converting it back to a draft cancels the run in progress. On a draft
the job of `Required CI` is skipped under another name: GitHub takes a skipped
required check for a passed one, even after the draft is marked ready. To check a
draft branch on hosted runners anyway, dispatch the CI workflow on that branch.
A re-run shard overwrites only its own successful manifest and stores its
diagnostics under the attempt number.

Two checks compare a pull request with copies on `main` that the branch cannot
rewrite: the core import guard and the conformance vectors. The
`frozen-reference` job runs both with full history on each pull request into
`main` that is not a draft, in either CI mode, and on dispatch. It is not part
of `Required CI`: a change to the guard's own code fails its comparison by
design, and the owner merges such a change after reading the failure.

A complete selective native review runs for hours, so it stays out of the
grouped suite. Run it separately with a recipe measured on the current
candidate:

```bash
.venv/bin/python tools/qualify_selective_review.py --output <new-directory> --extended-recipe <recipe.json> --execution-profile eight-hour
```

Manual native execution assumes the owner trusts the candidate code. Do not run
untrusted contributions on a development workstation with access to signing
keys or other credentials; use a disposable isolated host for those candidates.

## Packaging

Before proposing a release, build and inspect both distribution formats:

```bash
.venv/bin/python -m build --sdist --wheel --no-isolation --outdir /tmp/evidence-wiki-dist
.venv/bin/python -m twine check /tmp/evidence-wiki-dist/*
```

The wheel must contain the starter workspace, domain packs, and orchestrator
guide. The source distribution additionally carries development tools. Neither artifact should contain reports, caches, virtual environments,
scratch workspaces, or build output. One tool checks all of that and is the
gate both CI and the publishing workflow run:

```bash
.venv/bin/python tools/validate_installed_artifacts.py --dist-dir /tmp/evidence-wiki-dist
```

It checks archive membership against the packaging policy, installs the wheel
into a fresh virtual environment and exercises it from outside the checkout,
then unpacks the sdist, builds a wheel from it, and repeats the same checks on
that install. Its JSON summary records each artifact's SHA-256 digest. Pass
`--membership-only` for the fast archive check alone. A release is cut by bumping the version in
`pyproject.toml` and `src/evidence_wiki/__init__.py`, dating the changelog
heading, tagging the merged commit `v<version>`, and publishing a GitHub
Release; the publishing workflow in `.github/workflows/publish.yml` verifies
the tag, version, changelog heading, and built wheel before uploading. PyPI
uploads are intentionally unavailable from pull requests, tag pushes, and manual
workflow dispatches; only a published GitHub Release can start that workflow.

Release checks run concurrently against the commit recorded by the release
event. The final gate verifies complete execution evidence and the exact
distribution hashes before making the wheel and source archive available to
the publisher. Diagnostic reports remain separate from those packages.

### Releasing `evidence-wiki-core`

`evidence-wiki-core` has its own version number and its own releases, tagged
`core-v<version>`. The `v<version>` tags belong to `evidence-wiki`; each
publishing workflow skips the other's tags. On every pull request that is not a
draft, in either CI mode, `Required CI` needs the `Core distribution` job. It
builds the wheel and source archive twice, checks their names, contents and
metadata, installs them with pip into new environments, uses every module and
reproduces the recorded outcomes with the installed package, on Linux and macOS.
To run it locally, with access to a package index:

```bash
.venv/bin/python tools/qualify_core.py gate --outdir /tmp/evidence-wiki-core-dist
```

Before the first release, the repository owner adds a
[pending trusted publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
on PyPI with project name `evidence-wiki-core`, owner `Denissvgn`, repository
`evidence-wiki`, workflow name `publish-core.yml` and environment name `pypi`.
It does not reserve the name until the first upload. Both distributions publish
from the `pypi` environment, so its protection rules apply to both, and a rule
that limits tags must admit `core-v*` as well as `v*`.

To release:

1. On a branch, set the version in `tools/core-distribution/pyproject.toml` and
   give it a `## <version> - YYYY-MM-DD` heading in
   `tools/core-distribution/CHANGELOG.md`.
2. Optionally rehearse: run the `Core release qualification` workflow by hand on
   that branch. A rehearsal publishes nothing: it does not try PyPI, and it skips
   the check that the commit is on `main`.
3. Merge to `main`.
4. Publish a GitHub Release with the tag `core-v<version>`, choose the merged
   commit as its target, and leave "Set as the latest release" off. A later
   commit with the same version would pass every check too.

`.github/workflows/publish-core.yml` then checks the tag, project name, version
and changelog heading against the release commit, and that the commit is on
`main`. It checks that every recorded outcome that `main` ever had is still
there, unless the file's `ledger` records its replacement. It runs the checks of
the core code, and uploads to PyPI the same two files that passed the
`Core distribution` job of that run. The checks against `main` are part of the
tagged commit's own workflow, so they guard against a mistake, not against
someone who can push tags; only the environment's rules do that.

## Documentation

Update documentation whenever public behavior changes. Common destinations are:

- User setup: `workspace-template/docs/new-project-guide.md`
- Initialization profiles: `workspace-template/docs/workspace-initialization.md`
- Configuration: `workspace-template/docs/research-yml.md`
- Source records: `workspace-template/docs/source-manifest.md`
- Normalized records: `workspace-template/docs/normalized-source-format.md`
- Agent playbooks: `workspace-template/skills/`

Prefer explicit command examples over vague descriptions. A user should be able
to tell whether each command is read-only, a dry run, or writes files.

## Pull request checklist

- The change has clear supporting evidence.
- Required repository checks pass.
- `git diff --check` passes.
- New files are intentional and no scratch directories are present.
- Public behavior changes are documented.
