"""The identity of the script source that ``evidence-wiki-core`` is generated from.

``evidence_wiki.contract()`` computes it from the installed scripts and
``tools/build_core.py`` computes it while it builds. That tool loads this file by
path, so only the standard library is imported here.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

# The scripts that ``evidence-wiki-core`` ships, as tools/core-distribution/module-map.json lists them.
CORE_STEMS = (
    "_computation_contract",
    "_computation_expression",
    "_core_answers",
    "_core_artifacts",
    "_core_bounds",
    "_core_canonical",
    "_core_claims",
    "_core_market",
    "_core_numbers",
    "_core_packets",
    "_core_passages",
    "_core_quotes",
    "_core_records",
    "_core_requests",
    "_core_shapes",
    "_core_signatures",
    "_core_structured",
    "_core_temporal",
    "_core_words",
    "_html_usability_profile",
    "_market_simulation",
    "_packet_engine",
    "_review_dependency_contract",
    "_review_dependency_shapes",
    "_snapshot_qualifications",
    "_snapshot_verifier",
    "_yaml_safe",
)


def source_digest(sources: dict[str, bytes]) -> str:
    """Digest script names and contents; each is preceded by its length, and the names are sorted."""
    digest = hashlib.sha256(b"evidence-wiki-core-source/v1\0")
    for stem in sorted(sources):
        for part in (stem.encode("utf-8"), sources[stem]):
            digest.update(b"%d:" % len(part))
            digest.update(part)
    return "sha256:" + digest.hexdigest()


def installed_source_digest(scripts: Path) -> str:
    """The digest of the core scripts in the ``scripts`` directory."""
    return source_digest({stem: (scripts / f"{stem}.py").read_bytes() for stem in CORE_STEMS})
