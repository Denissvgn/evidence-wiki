"""Building blocks of EvidenceWiki verification: quotes, anchors, records, packets, snapshots, claims and answers.

Importing this package imports none of its modules.
"""

from __future__ import annotations

from typing import Any


def identity() -> dict[str, Any]:
    """Say which build this is and what it runs on, as a new JSON-ready dict.

    ``source_digest`` identifies the script source the build was generated from. It
    does not show that the installed files are unmodified.
    """
    import platform
    import unicodedata

    from ._build import SNAPSHOT_CONTRACTS, SOURCE_DIGEST, VERSION

    return {
        "version": VERSION,
        "source_digest": SOURCE_DIGEST,
        "snapshot_contracts": list(SNAPSHOT_CONTRACTS),
        "python_version": platform.python_version(),
        "unicode_version": unicodedata.unidata_version,
    }
