"""The stored conformance vectors, run through ``evidence_wiki.verification``.

The vector files under ``tests/fixtures/core-conformance/`` freeze what the packaged
scripts do. Here the same vectors, with the same stored expectations, run against the
public functions that wrap those scripts, so a wrong argument order, a dropped argument
or a rewritten result in the wrapper fails the vector the script itself passes. Nothing
in this module computes an expected value.

Only the vectors of functions the module exposes are run. Each stem is presented to the
harness as a module holding the wrapper under the script's own name, which is all the
harness asks of a target; the classes the encoder must recognise by identity come from
the loaded script, and every function and class a vector calls is the one the wrapper
returns.
"""

from __future__ import annotations

import dataclasses
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from evidence_wiki import verification  # noqa: E402
from evidence_wiki._script_host import load_packaged_script, shared_assets_root  # noqa: E402
from tests import _conformance as conformance  # noqa: E402


def validate_document(path, frontmatter, body, *, manifest_by_id, normalized_root, project_root=None, config=None):
    """The vectors name ``project_root``; the public function has none, because it is always absent."""
    assert project_root is None, "the public function takes no workspace root"
    return verification.validate_document(path, frontmatter, body, manifest_by_id=manifest_by_id,
                                          normalized_root=normalized_root, config=config)


#: stem -> the names its vectors call, each as the public module provides it.
EXPOSED: dict[str, dict[str, Callable[..., Any] | type]] = {
    "verify_quotes": {"quote_match": verification.quote_match, "resolve_anchor": verification.resolve_text_anchor},
    "_structured_view": {"resolve_pointer": verification.resolve_pointer,
                         "expected_matches": verification.anchor_expected_matches},
    "_normalized_contract": {"split_record": verification.split_record, "validate_document": validate_document},
    "_computation_expression": {"references": verification.expression_references,
                                "Evaluator": verification.Evaluator, "Value": verification.Value,
                                "ComputationInvalid": verification.ComputationInvalid},
}
#: The functions of ``evidence_wiki.verification``, and the vector target each one answers to.
FUNCTIONS = {"quote_match": "quote_match", "resolve_text_anchor": "resolve_anchor",
             "resolve_pointer": "resolve_pointer", "anchor_expected_matches": "expected_matches",
             "split_record": "split_record", "validate_document": "validate_document",
             "expression_references": "references", "Evaluator": "Evaluator", "Value": "Value"}


@dataclasses.dataclass(frozen=True)
class PublicModule:
    """A conformance target whose stems are the public functions that wrap them."""

    name: str
    exposed: dict

    def load(self, stem: str) -> ModuleType:
        shim = ModuleType(f"verification_{stem}")
        for name, provided in self.exposed[stem].items():
            setattr(shim, name, provided)
        script = load_packaged_script(shared_assets_root(), stem)
        for name, value in vars(script).items():
            # Dataclasses the encoder names by identity, such as ``Violation``: the script's own.
            if isinstance(value, type) and value.__module__ == script.__name__ and not hasattr(shim, name):
                setattr(shim, name, value)
        return shim

    def fresh(self, stem: str) -> ModuleType:
        return self.load(stem)

    def source(self, stem: str) -> str | None:
        return None


TARGET = PublicModule("verification", EXPOSED)


def exposed_groups(target: PublicModule) -> list:
    """The vector groups of every function ``target`` exposes, run against it alone."""
    suite = conformance.Suite("tests/test_verification_conformance.py",
                              [item for item in conformance.read_vector_files() if item.stem in target.exposed],
                              targets=(target,))
    return [group for group in suite.vector_checks()
            if group.function.split(".")[0] in target.exposed[group.stem] and group.function != "ComputationInvalid"]


GROUPS = exposed_groups(TARGET)


@pytest.mark.parametrize("group", GROUPS, ids=str)
def test_vectors_through_the_public_module(group):
    reason = group.check()
    if reason:
        pytest.skip(reason)


def test_every_public_function_runs_vectors():
    covered = {group.function.split(".")[0] for group in GROUPS}
    assert set(FUNCTIONS.values()) <= covered
    assert all(group.vectors for group in GROUPS)


def test_the_public_module_has_exactly_the_functions_the_vectors_cover():
    assert set(verification.__all__) - {"ComputationInvalid"} == set(FUNCTIONS)


@pytest.mark.parametrize("stem,name,wrong", [
    ("verify_quotes", "quote_match", lambda text, quote: verification.quote_match(quote, text)),
    ("verify_quotes", "resolve_anchor", lambda frontmatter, body, hint: verification.resolve_text_anchor(frontmatter, body, None)),
    ("_structured_view", "resolve_pointer", lambda obj, pointer: verification.resolve_pointer(obj, "")),
    ("_structured_view", "expected_matches", lambda target, expected: True),
    ("_normalized_contract", "split_record", lambda text: (None, text, "missing YAML frontmatter")),
    ("_normalized_contract", "validate_document", lambda *args, **kwargs: []),
    ("_computation_expression", "references", lambda expression: set()),
])
def test_a_wrong_wrapper_fails_its_vectors(stem, name, wrong):
    """Each kind of function can fail here: swapped arguments or a constant result turns its vectors red."""
    broken = PublicModule(f"verification-broken-{name}", {**EXPOSED, stem: {**EXPOSED[stem], name: wrong}})
    groups = [group for group in exposed_groups(broken) if group.stem == stem and group.function == name]
    assert len(groups) == 1
    with pytest.raises(AssertionError):
        groups[0].check()
