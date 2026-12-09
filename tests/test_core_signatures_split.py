"""The handoff signing and verification code lives in a core stem, and every old name still reaches it.

``_core_signatures`` holds the signature format, the payload, the signing and the verification that
``_handoff_signature`` defined. The old stem keeps each name, bound to the core object, and keeps the
code that reads the environment and the project directory.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED_NAMES = (
    "HANDOFF_FIELDS",
    "SIGNATURE_PREFIX",
    "HANDOFF_SIGNATURE_INVALID",
    "STATUS_VERIFIED",
    "STATUS_INVALID",
    "STATUS_UNSIGNED",
    "STATUS_UNCONFIGURED",
    "HandoffSignatureVerification",
    "canonical_handoff_payload",
    "sign_handoff",
    "signature_details",
    "verify_handoff_signature",
)
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_signatures_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    stem = fresh(tree, "_handoff_signature")
    core = stem._core_signatures
    for name in MOVED_NAMES:
        assert getattr(stem, name) is getattr(core, name), name
    assert stem.sign_handoff.__module__ == "_core_signatures"
    assert stem.HandoffSignatureVerification.__module__ == "_core_signatures"


@each_tree
def test_the_environment_and_file_readers_stay_in_the_engine_stem(tree):
    stem = fresh(tree, "_handoff_signature")
    for name in ("handoff_secret", "project_handoff_verification"):
        assert getattr(stem, name).__module__ == stem.__name__, name
        assert not hasattr(stem._core_signatures, name), name


@each_tree
def test_project_verification_calls_the_core_verifier_with_the_configured_secret(tree, tmp_path, monkeypatch):
    stem = fresh(tree, "_handoff_signature")
    monkeypatch.setenv(stem.ENV_SECRET_NAME, "workspace-secret")
    handoff = {"task_id": "t", "requested_by": "r", "chain_run_id": "c"}
    signature = stem._core_signatures.sign_handoff(handoff, "workspace-secret")
    verified = stem.project_handoff_verification(tmp_path, {"handoff": handoff, "handoff_signature": signature})
    assert type(verified) is stem._core_signatures.HandoffSignatureVerification
    assert verified.status == stem.STATUS_VERIFIED
    monkeypatch.setenv(stem.ENV_SECRET_NAME, "other-secret")
    refused = stem.project_handoff_verification(tmp_path, {"handoff": handoff, "handoff_signature": signature})
    assert (refused.status, refused.error_code) == (stem.STATUS_INVALID, stem.HANDOFF_SIGNATURE_INVALID)


@each_tree
@pytest.mark.parametrize(("stem_name", "names"), [
    ("init_research_workspace", ("sign_handoff", "handoff_secret")),
    ("intake_questions", ("verify_handoff_signature", "handoff_secret")),
])
def test_consumers_hold_the_core_functions(tree, stem_name, names):
    module = fresh(tree, stem_name)
    engine_stem_globals = module.handoff_secret.__globals__
    for name in names[:1]:
        function = getattr(module, name)
        assert function.__module__ == "_core_signatures"
        # The function comes from the one core module the engine stem the consumer loaded bound.
        assert function.__globals__ is engine_stem_globals["_core_signatures"].__dict__
