"""The packet delivery checks that need no workspace live in a core stem, and every old name still reaches them.

``_core_packets`` holds the delivery path, strict JSON and manifest checks of ``_qualified_packet``, the
identity of the default packet validator and the identities of earlier ones. It imports neither the
validator package nor ``_packet_engine``, which pins that package, so the validator identity is written
out in the core and must stay equal to the pin.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from tests._script_loader import load_isolated_module_uncached

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
MOVED = ("VALIDATOR", "SUPERSEDED_VALIDATORS", "MANIFEST", "MAX_FILES", "MAX_DEPTH", "portable_path", "strict_json",
         "validate_delivery")
_LOADS = itertools.count()
each_tree = pytest.mark.parametrize("tree", TREES)


def fresh(tree: str, stem: str):
    return load_isolated_module_uncached(f"core_packets_split_{stem}_{next(_LOADS)}", REPO_ROOT / tree / f"{stem}.py")


@each_tree
def test_every_moved_name_is_the_core_object(tree):
    packet = fresh(tree, "_qualified_packet")
    core = packet._core_packets
    for name in MOVED:
        assert getattr(packet, name) is getattr(core, name), name
    assert all(getattr(core, name).__module__ == "_core_packets" for name in MOVED if callable(getattr(core, name)))


@each_tree
def test_the_core_refuses_with_the_shared_intake_class(tree):
    packet = fresh(tree, "_qualified_packet")
    core = packet._core_packets
    assert core.IntakeInvalid is packet._core_records.IntakeInvalid is packet.IntakeInvalid
    assert core.PROFILE == packet._core_records.PACKET_PROFILE == packet.PROFILE
    with pytest.raises(core.IntakeInvalid, match="delivery_manifest_missing"):
        core.validate_delivery({}, "data:a")


@each_tree
def test_the_validator_identity_names_the_pinned_engine(tree):
    core = fresh(tree, "_core_packets")
    engine = fresh(tree, "_packet_engine")
    assert core.VALIDATOR == f"{engine.ENGINE_DISTRIBUTION}/{engine.ENGINE_VERSION}:context-packet-validation/v1"
    assert core.VALIDATOR not in core.SUPERSEDED_VALIDATORS


@each_tree
def test_the_core_stem_imports_no_engine_stem(tree):
    source = (REPO_ROOT / tree / "_core_packets.py").read_text(encoding="utf-8")
    imported = {line.split()[1] for line in source.splitlines() if line.startswith(("import ", "from "))}
    assert imported == {"__future__", "hashlib", "json", "re", "typing", "_core_records"}
