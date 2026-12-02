"""Conformance vectors for the computation stems, run against every shipped scripts tree.

The vector files this module runs are the ones under ``tests/fixtures/core-conformance/``
whose header names this module. Expectations are stored, never recomputed here; see
``tests/fixtures/core-conformance/README.md``.
"""

import pytest

from tests import _conformance as conformance

SUITE = conformance.Suite.for_module(__file__)


def test_this_module_owns_vector_files():
    assert SUITE.files, f"no vector file names {SUITE.module} as its module"


@pytest.mark.parametrize("check", SUITE.file_checks(), ids=str)
def test_vector_file_is_well_formed(check):
    check.check()


@pytest.mark.parametrize("check", SUITE.surface_checks(), ids=str)
def test_function_list_matches_stem(check):
    check.check()


@pytest.mark.parametrize("check", SUITE.vector_checks(), ids=str)
def test_vector(check):
    check.check()
