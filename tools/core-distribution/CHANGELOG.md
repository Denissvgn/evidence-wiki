# Changelog

## [Unreleased]

### Added

- First version of `evidence_wiki_core`: canonical JSON and content identifiers,
  quote and anchor verdicts, record validation, handoff signatures, computation
  declarations, context packet delivery, market and temporal checks, and offline
  snapshot verification.
- `evidence_wiki_core.identity()`: the version, the digest of the script source the
  build was generated from, the snapshot contracts it verifies, and the Python and
  Unicode versions it runs on. `evidence_wiki.contract()` reports the same digest
  for the same source.
- Type information (`py.typed`).
- Without PyYAML, importing a module that needs an extra raises
  `ModuleNotFoundError` with a message that names the extra.
