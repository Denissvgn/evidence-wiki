# Changelog

## 0.1.0 - 2026-12-31

### Added

- First version of `evidence_wiki_core`: canonical JSON and content identifiers,
  quote and anchor verdicts, record validation, handoff signatures, computation
  declarations, context packet delivery, market and temporal checks, and offline
  snapshot verification.
- `evidence_wiki_core.identity()`: the version, the digest of the script source the
  build was generated from, the snapshot contracts it verifies, and the Python and
  Unicode versions it runs on. `evidence_wiki.contract()` reports the same digest
  for the same source in releases of `evidence-wiki` after 1.1.2.
- Type information (`py.typed`).
- `claims`, `answers` and `passages`: checks on the quotes, numbers, comparisons
  and citations of what a model wrote, and a search for the passages that fit a
  question. Their request schemas describe each operation and field. No extra is
  needed.
- `python -m evidence_wiki_core`: runs these on a JSON request from standard input
  and writes the result as one line of JSON.
- `operations.json` in the package: the descriptions and schemas of the
  operations, for hosts that do not run Python.
- Without PyYAML, importing a module that needs an extra raises
  `ModuleNotFoundError` with a message that names the extra.
