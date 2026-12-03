"""Conformance vectors for the normalized-record stems, run against every shipped scripts tree.

The stems are the ones whose vector files under ``tests/fixtures/core-conformance/``
belong to this module by name. Expectations are stored, never recomputed here, and the
harness defines every test; see ``tests/fixtures/core-conformance/README.md``.
"""

from tests import _conformance as conformance

conformance.define_tests(__file__, globals())
