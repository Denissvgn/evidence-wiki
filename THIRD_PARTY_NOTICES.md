# Third-Party Notices

The EvidenceWiki source distribution contains project-authored synthetic test fixtures under
`tests/fixtures/`, and the third-party fixtures named below. The project-authored fixtures are covered by this repository's MIT license.
All other project-authored source code, documentation, templates, and examples
are also released under the repository MIT license.
Provider names, standards designations, publication identifiers, and reserved or
public URLs in a project-authored fixture are factual reference metadata; they do not indicate
that a provider response, paper, standard, or website has been redistributed.

The PDF extraction fixtures are synthetic parser inputs. Their directory names
retain historical reference identifiers so regression tests remain stable, but
their prose and layout text were authored for this project and are not excerpts
from the referenced papers.

`tests/fixtures/fixture-provenance.yml` is the authoritative path-to-rights
inventory. A release check fails when a distributed fixture is not covered by
exactly one inventory entry. If a future test genuinely requires third-party
content, its entry must record the source work, version, origin and terms URLs,
retrieval date, rights holder where known, redistribution permission,
attribution, transformations, and every shipped path before the content lands.

The following fixtures are the exceptions, each recorded in the inventory as
`redistributable_third_party`.

`tests/fixtures/retired-scripts/shipped-versions.tar.xz` (inventory entry
`retired-packet-validator-scripts`) holds every shipped version of the retired
`_packet_vendor_services_*.py` workspace
scripts, which contained the offline packet validation closure of `agent-wiki-cli`
1.8.0 and 4.0.0, copyright 2026 Denis Sivagin, under the MIT license, as adapted
for EvidenceWiki. Each archived module carries the complete permission and
copyright notice, which is also in `tests/fixtures/retired-scripts/LICENSE-agent-wiki-cli.txt`.
These bytes serve only to confirm that an upgrade removes exactly those
versions from a workspace; no workspace script imports them.

`tests/fixtures/qualified-context-packets/packets.json` (inventory entry
`upstream-qualified-context-packets`) holds eight qualified-context packet
documents. Seven are copied unchanged from the conformance
cases that `agent-wiki-cli` 6.2.0 publishes for its packet schemas v1 and v2
(`llm_wiki_cli/schemas/conformance/llm-wiki-qualified-context-packet-v1.cases.json`
and `-v2.cases.json` in the wheel `agent_wiki_cli-6.2.0-py3-none-any.whl`, sha256
`538afaacec19b149696b451b039e988df7835a9cfdc7ffd8c42b610b9381dcb2`), copyright 2026 Denis
Sivagin, under the MIT license. Their keys in the file carry a `v1-` or `v2-` prefix for the
schema; the case names as published are kept in each entry's `upstream_case`. The eighth is derived from one of them: the
path policy receipt is changed and the packet identifier recomputed, and the file
marks it as derived. The complete permission and copyright notice is in
`tests/fixtures/retired-scripts/LICENSE-agent-wiki-cli.txt`. The packets serve as inputs to
conformance tests of the pinned validator; no workspace script imports them.

`tests/fixtures/labelled-pairs/passages/` holds paragraphs of 14 openly licensed publications, one inventory
entry for each: `labelled-pairs-insects-2017`, `labelled-pairs-insects-2024`, `labelled-pairs-climate-2023`, `labelled-pairs-climate-2024`, `labelled-pairs-prices-2026-09`, `labelled-pairs-prices-2026-10`, `labelled-pairs-long-contexts`, `labelled-pairs-overweight`, `labelled-pairs-lyme`, `labelled-pairs-iron`, `labelled-pairs-anaemia-criteria`, `labelled-pairs-glaciers`, `labelled-pairs-snow-dust`, `labelled-pairs-climate-japan`.
They are not covered by this repository's MIT license. Eleven are licensed under Creative Commons Attribution 4.0
International, two under the Open Government Licence v3.0 and one under the Public Data License 1.0 of Japan.
`tests/fixtures/labelled-pairs/SOURCES.md` gives the title, the authors, the source and the licence of each, and says
what was changed. The statements about them in `pairs.jsonl` were written for this project; many are wrong on
purpose and say nothing about the works or their authors.

`tests/fixtures/recorded-runs/` holds what a language model answered to questions about three of these works, with
sentences quoted from them: `recorded-runs-prices` (Open Government Licence v3.0) and `recorded-runs-overweight`
(Creative Commons Attribution 4.0 International). The statements in the answers are the model's, not those of the
authors.

`tests/fixtures/contradictions/answers.jsonl` holds what a language model answered about pairs of statements on
ten of these works, with sentences quoted from them: `contradiction-answers` (Creative Commons Attribution 4.0
International, and for the two price bulletins the Open Government Licence v3.0; see `SOURCES.md`). The labels in the
answers are the model's, not those of the authors.

`tests/fixtures/retractions/crossref-works.jsonl` holds notices that the Crossref REST API listed about 30 published
works, cut to DOIs, types, sources and dates (inventory entry `crossref-work-notices`). Crossref states that almost
none of its metadata is subject to copyright and that it may be used for any purpose; see
`tests/fixtures/retractions/SOURCES.md`.

Runtime and development dependencies retain their own copyright and license
terms. Dependency inventories and notices do not relicense those projects.

The Python distribution declares PyYAML (MIT), ruamel.yaml (MIT), pypdf
(BSD-3-Clause), and llm-wiki-engine (MIT, Denis Sivagin) as runtime
dependencies. They are resolved and installed by the
user's Python package installer; their source code is not vendored into this
repository.

Poppler is an optional system dependency used only by the explicit
`pdftotext` compatibility backend. The EvidenceWiki Python wheel does not
bundle or install Poppler; the repository Containerfile installs Debian's
`poppler-utils` package into the runtime image. Poppler and that
operating-system package retain their own upstream copyright and license terms.
