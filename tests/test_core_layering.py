"""Imports out of the code that forms the verification core may only disappear.

The verification core is a set of workspace script stems, and of names inside mixed stems,
that will be split out of ``workspace-template/scripts/`` into ``_core_*`` stems. Core code may
import only the standard library, PyYAML, tzdata, ``llm_wiki_engine`` (only from the code that
becomes the packet stem) and other core stems. Today it still reaches engine stems. This module
freezes those edges so that they can only go away.

What the analyser reads. Source text, with :mod:`ast`; it never imports a script. In code bound
for the core it records:

* imports at any depth, of a sibling stem that is not core, of a third-party package outside the
  allow-list, of ``llm_wiki_engine`` outside the packet code, and relative imports;
* any import of or reference to a loader-capable standard module or name (``importlib``,
  ``runpy``, ``pickle``, ``builtins``, ``gc``, ``sys.modules``, ``types.FunctionType``, the
  builtins ``__import__``, ``exec``, ``eval``, ``compile``, ``globals``, ``vars`` and the others in
  ``LOADER_MODULES``, ``LOADER_NAMES`` and ``LOADER_BUILTINS``), and introspection attributes
  such as ``__dict__`` or ``__globals__``;
* any PyYAML name outside ``YAML_SAFE``, and ``yaml.load``-style calls whose ``Loader`` is not a
  safe loader (``SafeLoader``, ``CSafeLoader``, or a core class derived from one);
* a module object used other than by reading an attribute (assigned, passed, given to
  ``getattr``/``vars``);
* the stem each ``load_workspace_module``, ``import_module``, ``__import__``, ``run_module`` or
  ``sys.modules`` access names, and each call of a function that forwards its argument to one;
  a load whose target is not a literal is a ``<dynamic>`` edge. Reading a module-level cache that
  loads are stored in counts as that load. Attribute reads on a loaded module name the attribute;
* a name a core stem only re-exports from a forbidden module (``target via stem``).

Keys. A baseline entry is ``[stem, target]``. For a mixed stem, only code bound for the core
counts: the listed core names and every top-level name they reach in the stem. Refactoring inside
that set, such as extracting a private helper, changes no entry. A core name that reaches a name
listed as staying with the engine is an edge ``stem.name``. Engine-side code of a mixed stem is
not checked. The packet permission covers the listed packet names and what only they reach.

The baseline, ``tests/fixtures/core-layering/baseline.json``, lists today's edges. An edge in the
code and not in the file fails; an entry in the file and not in the code fails and asks for the
entry to be deleted. Nothing writes that file.

What pins it, and what does not:

* Every run checks that each entry's digest is in ``FROZEN_ENTRY_DIGESTS``, that the count does not
  exceed ``BASELINE_CEILING``, and that the membership matches ``CORE_MEMBER_COUNT`` and
  ``MEMBERSHIP_DIGEST``. All of these live in this module. An author who edits this module and the
  baseline in the same commit can satisfy them: they make a loosening a deliberate second edit,
  not an impossible one.
* Hosted CI checks out one commit with no history, so the two history tests below skip there.
  No automated run compares this module or the baseline with a copy the author cannot rewrite.
* The comparison with history is a manual step for a reviewer, with full history::

      .venv/bin/python -m tests.test_core_layering --verify-against origin/main

  It fails, and does not skip, when history, the basis commit, a remote-tracking reference or
  the reference's copy of this module is missing. It checks that every entry is an edge of the
  basis commit's tree. Once this module is on the default branch it also checks, against the
  copy at the merge base, that every module-level constant is classified in ``CONSTANT_POLICY``
  and that none loosened; that no core stem or core name left the membership while the code
  still has it; and that the baseline only lost entries. It lists each function or class of this
  module that changed as needing review: whether such a change weakens the guard cannot be
  judged mechanically.
* Until this module is on the default branch, nothing stops ``BASIS_COMMIT`` from moving to a
  later commit that already has a new edge. After that it may not change.

Blind spots: a module reached through an object graph other than the listed introspection
attributes; ``str.encode``/``bytes.decode`` with a codec name, which imports from ``encodings``;
a load whose result is kept in a local variable and then used (the load is the edge, the
attributes used are not); a safe loader subclass defined in core code that registers its own
constructors; another process started by core code; and changes to the analyser itself.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TREES = ("workspace-template/scripts", "examples/urban-heat-resilience-workspace/scripts")
SOURCE_TREE = TREES[0]
MODULE_RELATIVE = "tests/test_core_layering.py"
BASELINE_RELATIVE = "tests/fixtures/core-layering/baseline.json"
BASELINE_PATH = REPO_ROOT / BASELINE_RELATIVE
BASELINE_FORMAT = "evidence-wiki-core-layering-baseline"
BASELINE_FORMAT_VERSION = 2

#: The commit whose script tree every baseline entry was taken from.
BASIS_COMMIT = "a5882a9a082e80f4224c25d64338d6d58f02107a"
#: The reference the in-suite history test compares with. It must be a remote-tracking ref.
DEFAULT_REF = "origin/main"
#: The baseline never holds more entries than this. Lower it when entries are deleted.
BASELINE_CEILING = 65
#: First 16 hex digits of SHA-256 over each entry's fields joined by U+001F.
FROZEN_ENTRY_DIGESTS = frozenset({
    "017afe671f39d8b5", "0abe7114e9644ef9", "113e4d41bf95a113", "157e0eac5e057dbd", "1a06dd0381b60114", "1cd63094790f6ae3",
    "1ef8494a00fd9a97", "2216d9ecd346125f", "240dd06913fe327e", "24a327b67f634798", "27302e286adacbf3", "2817c7212e691cf2",
    "28aa6e252a67ed82", "328a189a70347975", "35f2520503821498", "423bdd13dd2a45fc", "430f4a7b57484195", "431af4d5dc8d1c43",
    "474db4c980d6f45f", "47d4487d0032bf06", "4d47c2d2513c60f3", "52fa501edb279622", "5541ae348115f8fd", "5dfbd7ccdc4582fd",
    "65296041e8b85980", "665970b861da290c", "7177618244b5dffe", "7297c80d9ba052a4", "76333fc2b1c3178c", "76f00354f348c7e9",
    "7aa5b3aa53f2e38d", "7d98d155dc9c9129", "807694b947f1529e", "8366b7dca11a103f", "87029bb5ddafa1e1", "880bed4682040f94",
    "8aebce53078d7bb9", "8c68d9c9411747ea", "97963e7975bc042c", "97e35a928a83d41d", "9ce33243ef19f8a4", "9d161444e1e26893",
    "9db9dff8b64263e6", "a836deca85ec7823", "ac35b51e13da0237", "adc53fa78ece0592", "b4c318a999babfe9", "c16c279d186ca9e1",
    "c8143becb1b0aed9", "cb9a760cba5aa668", "d09a9a27225b562e", "d45531d2a60d6748", "d50668ff00e17c65", "da00bf00a7c138e8",
    "dbd0d5eea8c4e69c", "dce9f9644556e3c8", "dcf43aa797ba8a5b", "e084266fed523b49", "e94adc29ae4662d1", "f1124c88f2107385",
    "f27c75e0378a71de", "f6e62b61023051e0", "f8f33c9de5633b57", "fa8f6cb1d6bc52f7", "fc108549f9d4d1c6",
})
#: How many stems and names the core membership lists, and a digest of the list.
CORE_MEMBER_COUNT = 75
MEMBERSHIP_DIGEST = "788571ea8846606f"

# ---------------------------------------------------------------------------------------
# Membership of the verification core
# ---------------------------------------------------------------------------------------

#: Every stem with this prefix is a core stem from the commit that creates it.
CORE_PREFIX = "_core_"
#: The core stem that may import the packet validator package.
PACKET_STEM = "_core_packets"
#: Third-party top-level packages any core code may import.
ALLOWED_THIRD_PARTY = ("tzdata", "yaml")
#: Third-party packages only the packet code may import.
PACKET_THIRD_PARTY = ("llm_wiki_engine",)

#: Effect-free stems that join the core whole and keep their names.
WHOLE_CORE_STEMS = (
    "_academic_identity",
    "_computation_contract",
    "_computation_expression",
    "_html_usability_profile",
    "_market_simulation",
    "_request_kinds",
    "_request_scope",
    "_snapshot_qualifications",
    "_snapshot_verifier",
    "_yaml_safe",
)

#: Mixed stems. ``core``: names that move to a ``_core_*`` stem. ``engine``: names that stay,
#: so a core name referring to one is an edge. Any other top-level name joins the core when a
#: core name reaches it. ``packet``: core names bound for the packet stem.
SPLIT_STEMS = {
    "_evidence_authority": {
        "core": ("EvidenceInvalid", "bounded_list", "digest", "exact_object", "name", "timestamp"),
        "engine": ("authority_basis", "load_trust", "observed_execution", "read_host_policy", "verify_attestation"),
        "packet": (),
    },
    "_evidence_revision": {
        "core": ("canonical_bytes", "content_id"),
        "engine": (
            "WorkspaceRevision",
            "capture_windows_files",
            "capture_workspace",
            "observation",
            "observe_tree",
            "read_observed_file",
            "windows_refusal",
        ),
        "packet": (),
    },
    "_evidence_usage": {
        "core": ("CLAIM_KEYS",),
        "engine": (
            "UsageState",
            "UsageView",
            "authenticated",
            "command_role",
            "configured",
            "current_view",
            "decode_files",
            "qualify_revision",
            "references",
            "selection",
            "source_descriptor",
            "transact",
            "unique_names",
            "validate_command",
            "validate_grant",
            "validate_scrub",
            "workspace_binding",
        ),
        "packet": (),
    },
    "_execution_evidence": {
        "core": ("profile_for",),
        "engine": (
            "assess_verification",
            "bound_artifact",
            "inspect_execution",
            "normalized_issues",
            "optional_artifact",
            "profile_description",
            "text_list",
            "validate_closure",
            "validate_generation",
            "validate_receipt",
        ),
        "packet": (),
    },
    "_handoff_signature": {
        "core": (
            "HandoffSignatureVerification",
            "canonical_handoff_payload",
            "sign_handoff",
            "signature_details",
            "verify_handoff_signature",
        ),
        "engine": ("handoff_secret", "project_handoff_verification"),
        "packet": (),
    },
    "_market_evidence": {
        "core": ("profile_for", "qualify_cutoff", "validate_captured", "validate_closure"),
        "engine": ("consumer_issues", "inspect_market", "normalized_issues"),
        "packet": (),
    },
    "_normalized_contract": {
        "core": (
            "check_format_version",
            "check_frontmatter",
            "check_parse_warnings",
            "check_rendered_coverage",
            "check_sections",
            "split_record",
            "validate_rendered_coverage_block",
            "validate_structured_payload",
            "validate_structured_view_block",
        ),
        "engine": (
            "_CAPTURE_VALIDATION_MODULES",
            "_check_sidecar_file",
            "check_execution_evidence",
            "check_host_capture",
            "check_manifest_agreement",
            "check_market_evidence",
            "check_qualified_packet",
            "check_structured_view",
            "check_usage_evidence",
            "validate_document",
            "validate_record",
        ),
        "packet": (),
    },
    "_qualified_packet": {
        "core": (
            "IntakeInvalid",
            "SUPERSEDED_VALIDATORS",
            "VALIDATOR",
            "portable_path",
            "profile_for",
            "strict_json",
            "validate_delivery",
        ),
        "engine": ("capture_delivery", "inspect_packet", "normalized_issues", "observe_delivery", "open_directory"),
        "packet": ("SUPERSEDED_VALIDATORS", "VALIDATOR", "portable_path", "strict_json", "validate_delivery"),
    },
    "_record_artifacts": {
        "core": (
            "artifact_path",
            "closure_identity",
            "file_binding",
            "json_document",
            "validate_file_bounds",
            "validate_members",
        ),
        "engine": ("capture_artifacts", "observe_artifacts"),
        "packet": (),
    },
    "_strict_contract": {
        "core": ("validate_shape",),
        "engine": (
            "_VALIDATION_SHAPES",
            "claims_document",
            "dependency_contract",
            "document",
            "policy_document",
            "review_document",
            "schema_documents",
            "validate_document_shape",
        ),
        "packet": (),
    },
    "_structured_view": {
        "core": (
            "PointerFailureKind",
            "PointerResolution",
            "canonical_scalar",
            "expected_matches",
            "is_array_index_token",
            "is_scalar",
            "normalize_pointer",
            "parse_decimal",
            "resolve_pointer",
            "unescape_token",
        ),
        "engine": ("load_sidecar", "resolve_anchor", "sidecar_path"),
        "packet": (),
    },
    "_temporal_contract": {
        "core": ("availability_receipt", "qualify_time", "request_document", "require", "source_times"),
        "engine": ("authenticate_availability",),
        "packet": (),
    },
    "_usage_gate": {
        "core": ("claims", "documents_with_metadata", "requires_authority"),
        "engine": (
            "UsageRefusal",
            "bytes_have_claims",
            "normalized_issues",
            "normalized_relative",
            "original_artifacts",
            "read_workspace_file",
            "refusal",
            "require_host_intake",
            "require_legacy_export",
            "require_unrestricted_legacy",
            "resolve_revision",
            "source_decision",
            "workspace_has_claims",
        ),
        "packet": (),
    },
    "verify_quotes": {
        "core": ("normalize_quote_text", "page_anchor", "quote_match", "resolve_anchor", "section_anchor"),
        "engine": (
            "load_config",
            "load_sibling_module",
            "main",
            "normalized_record_path",
            "normalized_root",
            "parse_args",
            "question_path",
            "run_verify",
            "stamp_question_verification",
            "structured_view_path",
            "timestamp_utc",
            "verify_anchor_entry",
            "verify_entry",
            "verify_question",
            "workspace_relative",
        ),
        "packet": (),
    },
}

#: Stems with conformance vectors that stay with the engine.
ENGINE_SIDE_VECTORED_STEMS = ("_packet_engine",)

# ---------------------------------------------------------------------------------------
# What core code may not reach
# ---------------------------------------------------------------------------------------

#: Calls that load a module named by one argument: (positional index, keyword name).
LOADERS = {
    "_workspace_module_loader.load_workspace_module": (1, "stem"),
    "builtins.__import__": (0, "name"),
    "importlib.__import__": (0, "name"),
    "importlib.import_module": (0, "name"),
    "runpy.run_module": (0, "mod_name"),
}
#: Standard modules that can import, unpickle, compile or reach loaded modules. Using one is an edge.
LOADER_MODULES = (
    "_imp",
    "_pickle",
    "annotationlib",
    "builtins",
    "code",
    "codeop",
    "copyreg",
    "ctypes",
    "gc",
    "imp",
    "importlib",
    "marshal",
    "multiprocessing",
    "pickle",
    "pkgutil",
    "pydoc",
    "runpy",
    "shelve",
    "timeit",
    "zipimport",
)
#: Names in otherwise allowed modules that can do the same.
LOADER_NAMES = (
    "inspect.get_annotations",
    "logging.config",
    "sys._getframe",
    "sys.meta_path",
    "sys.modules",
    "sys.path",
    "sys.path_hooks",
    "sys.path_importer_cache",
    "types.CodeType",
    "types.FunctionType",
    "types.LambdaType",
    "typing.get_type_hints",
)
#: Builtins that import, compile, evaluate or expose a namespace.
LOADER_BUILTINS = ("__builtins__", "__import__", "breakpoint", "compile", "eval", "exec", "globals", "help", "vars")
#: Attributes that reach namespaces, code or frames.
INTROSPECTION_ATTRIBUTES = (
    "__builtins__",
    "__closure__",
    "__code__",
    "__dict__",
    "__globals__",
    "__import__",
    "__loader__",
    "__spec__",
    "__subclasses__",
    "cr_frame",
    "f_back",
    "f_builtins",
    "f_globals",
    "f_locals",
    "gi_frame",
    "tb_frame",
)
#: The PyYAML names core code may use. Everything else in ``yaml`` is an edge.
YAML_SAFE = (
    "yaml.AliasEvent",
    "yaml.CSafeDumper",
    "yaml.CSafeLoader",
    "yaml.DocumentEndEvent",
    "yaml.DocumentStartEvent",
    "yaml.Event",
    "yaml.MappingEndEvent",
    "yaml.MappingNode",
    "yaml.MappingStartEvent",
    "yaml.Mark",
    "yaml.MarkedYAMLError",
    "yaml.Node",
    "yaml.SafeDumper",
    "yaml.SafeLoader",
    "yaml.ScalarEvent",
    "yaml.ScalarNode",
    "yaml.SequenceEndEvent",
    "yaml.SequenceNode",
    "yaml.SequenceStartEvent",
    "yaml.StreamEndEvent",
    "yaml.StreamStartEvent",
    "yaml.YAMLError",
    "yaml.error",
    "yaml.events",
    "yaml.nodes",
    "yaml.safe_dump",
    "yaml.safe_dump_all",
    "yaml.safe_load",
    "yaml.safe_load_all",
)
#: PyYAML calls allowed only with a safe ``Loader``.
YAML_LOADING = ("yaml.compose", "yaml.compose_all", "yaml.load", "yaml.load_all", "yaml.parse", "yaml.scan")
YAML_SAFE_LOADERS = ("yaml.CSafeLoader", "yaml.SafeLoader")
#: Git subcommands that read only. Anything else runs only inside a test's ``tmp_path``.
READ_ONLY_GIT = ("cat-file", "ls-tree", "merge-base", "rev-parse")

#: How each module-level name may differ from the default branch's copy: ``same``; ``ceiling``
#: (may not rise); ``subset`` (may only lose members); ``superset`` (may only gain members);
#: ``whole`` and ``split`` (the membership rules); ``free``.
CONSTANT_KINDS = ("ceiling", "free", "same", "split", "subset", "superset", "whole")
CONSTANT_POLICY = {
    "ALLOWED_THIRD_PARTY": "subset",
    "BASELINE_CEILING": "ceiling",
    "BASELINE_FORMAT": "same",
    "BASELINE_FORMAT_VERSION": "same",
    "BASELINE_PATH": "same",
    "BASELINE_RELATIVE": "same",
    "BASIS_COMMIT": "same",
    "COMPOUND_WRAPPERS": "superset",
    "CONSTANT_KINDS": "same",
    "CONSTANT_POLICY": "free",
    "CORE_MEMBER_COUNT": "free",
    "CORE_PREFIX": "same",
    "DEFAULT_REF": "same",
    "ENGINE_SIDE_VECTORED_STEMS": "subset",
    "Edge": "same",
    "FROZEN_ENTRY_DIGESTS": "subset",
    "INTROSPECTION_ATTRIBUTES": "superset",
    "INTROSPECTION_CASES": "superset",
    "LOADERS": "superset",
    "LOADER_BUILTINS": "superset",
    "LOADER_BUILTIN_CASES": "superset",
    "LOADER_EDGE": "free",
    "LOADER_IMPORT": "free",
    "LOADER_MODULES": "superset",
    "LOADER_MODULE_CASES": "superset",
    "LOADER_NAMES": "superset",
    "LOADER_NAME_CASES": "superset",
    "LOADER_SOURCE": "free",
    "MEMBERSHIP": "same",
    "MEMBERSHIP_DIGEST": "free",
    "MIXED": "free",
    "MIXED_SPLIT": "free",
    "MODULE_RELATIVE": "same",
    "PACKETS": "free",
    "PACKETS_SPLIT": "free",
    "PACKET_STEM": "same",
    "PACKET_THIRD_PARTY": "subset",
    "READ_ONLY_GIT": "subset",
    "RELAY": "free",
    "REPO_ROOT": "same",
    "SOURCE_TREE": "same",
    "SPLIT_STEMS": "split",
    "SYNTHETIC_POLICY": "free",
    "TREES": "same",
    "WHOLE_CORE_STEMS": "whole",
    "WRAPPER": "free",
    "YAML_LOADING": "subset",
    "YAML_SAFE": "subset",
    "YAML_SAFE_LOADERS": "subset",
    "_DYNAMIC": "same",
    "_MODULE_SCOPE": "free",
    "_SYS_MODULES": "same",
    "_TEXT_LIMIT": "same",
    "_WRITE_FUNCTIONS": "superset",
    "_WRITE_METHODS": "superset",
    "_WRITE_METHODS_TO": "superset",
}

_MODULE_SCOPE = "<module>"
_DYNAMIC = "<dynamic>"
_SYS_MODULES = "sys.modules"
_TEXT_LIMIT = 80

Edge = tuple[str, str]


@dataclass(frozen=True)
class Split:
    core: frozenset[str]
    engine: frozenset[str]
    packet: frozenset[str]


@dataclass(frozen=True)
class Membership:
    whole: frozenset[str]
    split: Mapping[str, Split]
    prefix: str = CORE_PREFIX
    packet_stem: str = PACKET_STEM
    allowed: frozenset[str] = frozenset(ALLOWED_THIRD_PARTY)
    packet_only: frozenset[str] = frozenset(PACKET_THIRD_PARTY)

    def is_whole(self, stem: str) -> bool:
        return stem in self.whole or stem.startswith(self.prefix)

    def checked(self, siblings: Iterable[str]) -> list[str]:
        return sorted(stem for stem in siblings if self.is_whole(stem) or stem in self.split)


def membership_from(whole: Iterable[str], split: Mapping[str, Mapping[str, Iterable[str]]], **extra) -> Membership:
    return Membership(
        whole=frozenset(whole),
        split={
            stem: Split(
                core=frozenset(parts.get("core", ())),
                engine=frozenset(parts.get("engine", ())),
                packet=frozenset(parts.get("packet", ())),
            )
            for stem, parts in split.items()
        },
        **extra,
    )


MEMBERSHIP = membership_from(WHOLE_CORE_STEMS, SPLIT_STEMS)


def membership_pin(whole: Iterable[str], split: Mapping[str, Mapping[str, Iterable[str]]]) -> tuple[int, str]:
    """How many stems and core names the membership lists, and a digest of the list."""

    listing = {
        "whole": sorted(whole),
        "split": {
            stem: {"core": sorted(parts["core"]), "packet": sorted(parts["packet"])}
            for stem, parts in sorted(split.items())
        },
    }
    count = len(listing["whole"]) + sum(len(parts["core"]) for parts in listing["split"].values())
    digest = hashlib.sha256(json.dumps(listing, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return count, digest


# ---------------------------------------------------------------------------------------
# The analyser
# ---------------------------------------------------------------------------------------


def _text(node: ast.AST | None) -> str:
    if node is None:
        return ""
    rendered = ast.unparse(node)
    return rendered if len(rendered) <= _TEXT_LIMIT else rendered[: _TEXT_LIMIT - 3] + "..."


def _bound_names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for element in target.elts for name in _bound_names(element)]
    if isinstance(target, ast.Starred):
        return _bound_names(target.value)
    return []


def _statement_names(statement: ast.stmt) -> list[str]:
    if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [statement.name]
    if isinstance(statement, ast.Assign):
        return [name for target in statement.targets for name in _bound_names(target)]
    if isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
        return _bound_names(statement.target)
    if isinstance(statement, ast.TypeAlias):
        return _bound_names(statement.name)
    return []


def _parameters(function: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[list[str], set[str]]:
    arguments = function.args
    positional = [arg.arg for arg in (*arguments.posonlyargs, *arguments.args)]
    return positional, set(positional) | {arg.arg for arg in arguments.kwonlyargs}


def _rebound(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    return {node.id for node in ast.walk(function) if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)}


def _call_argument(call: ast.Call, spec: tuple[int | None, str]) -> ast.expr | None:
    index, keyword = spec
    for item in call.keywords:
        if item.arg == keyword:
            return item.value
    if index is not None and index < len(call.args) and not any(
        isinstance(arg, ast.Starred) for arg in call.args[: index + 1]
    ):
        return call.args[index]
    return None


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _references(nodes: Iterable[ast.AST]) -> set[str]:
    return {
        inner.id
        for node in nodes
        for inner in ast.walk(node)
        if isinstance(inner, ast.Name) and not isinstance(inner.ctx, ast.Store)
    }


@dataclass
class StemFacts:
    """What one stem's source says, without running it."""

    stem: str
    tree: ast.Module
    #: Local name -> every dotted origin an import anywhere in the stem, or a top-level definition, gives it.
    aliases: dict[str, set[str]] = field(default_factory=dict)
    #: Names bound to module objects -> the modules.
    modules: dict[str, set[str]] = field(default_factory=dict)
    #: Module-level import bindings -> (module, imported name or None for a module).
    providers: dict[str, list[tuple[str, str | None]]] = field(default_factory=dict)
    import_nodes: list[ast.stmt] = field(default_factory=list)
    star_imports: list[ast.ImportFrom] = field(default_factory=list)
    module_nodes: list[ast.AST] = field(default_factory=list)
    units: dict[str, list[ast.AST]] = field(default_factory=dict)
    name_labels: dict[str, set[str]] = field(default_factory=dict)
    functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = field(default_factory=dict)
    classes: dict[str, ast.ClassDef] = field(default_factory=dict)
    values: dict[str, ast.expr] = field(default_factory=dict)
    wrappers: dict[str, tuple[int | None, str] | None] = field(default_factory=dict)
    opaque: dict[str, bool] = field(default_factory=dict)
    containers: set[str] | None = None

    @classmethod
    def parse(cls, stem: str, source: str) -> StemFacts:
        facts = cls(stem=stem, tree=ast.parse(source, filename=f"{stem}.py"))
        for node in ast.walk(facts.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    origin = alias.name if alias.asname else local
                    facts.aliases.setdefault(local, set()).add(origin)
                    facts.modules.setdefault(local, set()).add(origin)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    origin = f"{node.module}.{alias.name}"
                    facts.aliases.setdefault(alias.asname or alias.name, set()).add(origin)
                    if node.module.split(".")[0] in LOADER_MODULES:
                        facts.modules.setdefault(alias.asname or alias.name, set()).add(origin)
        facts._walk_module(facts.tree.body)
        return facts

    def _walk_module(self, body: list[ast.stmt]) -> None:
        for statement in body:
            if isinstance(statement, (ast.Import, ast.ImportFrom)):
                self.import_nodes.append(statement)
                self._provide(statement)
            elif isinstance(statement, (ast.If, ast.While)):
                self.module_nodes.append(statement.test)
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.For, ast.AsyncFor)):
                self.module_nodes.extend((statement.target, statement.iter))
                self._walk_module(statement.body)
                self._walk_module(statement.orelse)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                self.module_nodes.extend(statement.items)
                self._walk_module(statement.body)
            elif isinstance(statement, (ast.Try, ast.TryStar)):
                self._walk_module(statement.body)
                for handler in statement.handlers:
                    if handler.type is not None:
                        self.module_nodes.append(handler.type)
                    self._walk_module(handler.body)
                self._walk_module(statement.orelse)
                self._walk_module(statement.finalbody)
            else:
                self._unit(statement)

    def _unit(self, statement: ast.stmt) -> None:
        names = _statement_names(statement)
        if not names:
            self.module_nodes.append(statement)
            return
        label = ",".join(sorted(set(names)))
        self.units.setdefault(label, []).append(statement)
        for name in names:
            self.name_labels.setdefault(name, set()).add(label)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.functions[statement.name] = statement
            self.aliases.setdefault(statement.name, set()).add(f"{self.stem}.{statement.name}")
        elif isinstance(statement, ast.ClassDef):
            self.classes[statement.name] = statement
            self.aliases.setdefault(statement.name, set()).add(f"{self.stem}.{statement.name}")
        elif isinstance(statement, ast.Assign) and len(names) == 1 and len(statement.targets) == 1:
            self.values[names[0]] = statement.value

    def _provide(self, statement: ast.Import | ast.ImportFrom) -> None:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                local = alias.asname or alias.name.split(".")[0]
                module = alias.name if alias.asname else local
                self.providers.setdefault(local, []).append((module, None))
            return
        module = "." * statement.level + (statement.module or "")
        for alias in statement.names:
            if alias.name == "*":
                self.star_imports.append(statement)
            else:
                self.providers.setdefault(alias.asname or alias.name, []).append((module, alias.name))


def _is_inert_use(node: ast.AST, parent: ast.AST | None) -> bool:
    """A use of a module object that cannot hand it, or anything in it, to other code."""

    if isinstance(parent, ast.Compare):
        return all(isinstance(op, (ast.Is, ast.IsNot)) for op in parent.ops)
    if isinstance(parent, ast.UnaryOp):
        return isinstance(parent.op, ast.Not)
    if isinstance(parent, (ast.If, ast.While, ast.IfExp, ast.Assert)):
        return parent.test is node
    if isinstance(parent, ast.Call):
        return parent.func is node  # calling a name imported from a module; a module object is not callable
    return False


class TreeAnalysis:
    """Edges out of the core for one script tree, given its stem names and a source reader."""

    def __init__(self, siblings: Iterable[str], read: Callable[[str], str], membership: Membership):
        self.siblings = frozenset(siblings)
        self.read = read
        self.membership = membership
        self._facts: dict[str, StemFacts] = {}

    def facts(self, stem: str) -> StemFacts:
        if stem not in self._facts:
            facts = self._facts[stem] = StemFacts.parse(stem, self.read(stem))
            for name, value in facts.values.items():
                for target in self.load_targets(value, facts):
                    facts.modules.setdefault(name, set()).add(target)
                    facts.aliases.setdefault(name, set()).add(target)
        return self._facts[stem]

    # -- classification --------------------------------------------------------------

    def is_core_module(self, module: str) -> bool:
        return module in self.siblings and self.membership.is_whole(module)

    def violation(self, qualname: str, packet: bool) -> str | None:
        """The edge a reference to ``qualname`` is from core code, or None when it is allowed."""

        if qualname.startswith("."):
            return qualname
        parts = qualname.split(".")
        top, head = parts[0], ".".join(parts[:2])
        if top in self.siblings:
            return None if self.membership.is_whole(top) else head
        if top.startswith(self.membership.prefix):
            return head  # a core stem that is not in this tree cannot be what gets imported
        if top in LOADER_MODULES:
            return qualname if len(qualname) <= _TEXT_LIMIT else qualname[:_TEXT_LIMIT]
        for name in LOADER_NAMES:
            if qualname == name or qualname.startswith(name + "."):
                return name
        if top == "yaml":
            return None if len(parts) == 1 or head in YAML_SAFE else head
        if top == "__future__" or top in sys.stdlib_module_names or top in self.membership.allowed:
            return None
        if top in self.membership.packet_only:
            return None if packet else head
        return head

    def loader_capable(self, qualname: str) -> bool:
        top = qualname.split(".")[0]
        return top in LOADER_MODULES or any(qualname == n or qualname.startswith(n + ".") for n in LOADER_NAMES)

    # -- names -----------------------------------------------------------------------

    def qualnames(self, node: ast.AST, facts: StemFacts) -> set[str]:
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return set()
        bases = facts.aliases.get(node.id)
        if not bases:
            if node.id not in LOADER_BUILTINS:
                return set()
            bases = {f"builtins.{node.id}"}
        return {".".join([base, *reversed(parts)]) for base in bases}

    # -- loaders ---------------------------------------------------------------------

    def loader_spec(self, qualname: str) -> tuple[int | None, str] | None:
        if qualname in LOADERS:
            return LOADERS[qualname]
        module, _, name = qualname.rpartition(".")
        if module not in self.siblings:
            return None
        return self.wrapper_spec(self.facts(module), name)

    def wrapper_spec(self, facts: StemFacts, name: str) -> tuple[int | None, str] | None:
        """A top-level function that hands one of its own parameters to a loader is a loader.

        Its call sites are resolved like loader calls. The forwarding call inside it stays an
        unresolved edge of the function itself, since code outside the core may call it.
        """

        if name in facts.wrappers:
            return facts.wrappers[name]
        facts.wrappers[name] = None  # a recursive wrapper resolves to "not a loader" while in progress
        function = facts.functions.get(name)
        if function is None:
            return None
        positional, parameters = _parameters(function)
        rebound = _rebound(function)
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            for qualname in self.qualnames(node.func, facts):
                spec = self.loader_spec(qualname)
                argument = _call_argument(node, spec) if spec else None
                if isinstance(argument, ast.Name) and argument.id in parameters and argument.id not in rebound:
                    index = positional.index(argument.id) if argument.id in positional else None
                    facts.wrappers[name] = (index, argument.id)
                    return facts.wrappers[name]
        return None

    def opaque(self, qualname: str) -> bool:
        """A core-stem function that loads what its callers cannot name, other than a plain wrapper.

        Its own unresolved load is an edge of its stem already; this makes each call of it from
        another stem an edge too. A function in an engine stem needs none: importing it is the edge.
        """

        module, _, name = qualname.rpartition(".")
        if not self.is_core_module(module) or self.loader_spec(qualname) is not None:
            return False
        facts = self.facts(module)
        if name in facts.opaque:
            return facts.opaque[name]
        facts.opaque[name] = False  # recursion resolves to "not opaque" while in progress
        function = facts.functions.get(name)
        if function is None:
            return False
        for node in ast.walk(function):
            if isinstance(node, (ast.Name, ast.Attribute)) and any(
                self.loader_capable(q) for q in self.qualnames(node, facts)
            ):
                facts.opaque[name] = True
            elif isinstance(node, ast.Call):
                for qualname in self.qualnames(node.func, facts):
                    spec = self.loader_spec(qualname)
                    if (spec is not None and _literal(_call_argument(node, spec)) is None) or self.opaque(qualname):
                        facts.opaque[name] = True
        return facts.opaque[name]

    def load_targets(self, value: ast.expr, facts: StemFacts) -> set[str]:
        """The stems a loader call with a literal argument loads."""

        if not isinstance(value, ast.Call):
            return set()
        found = set()
        for qualname in self.qualnames(value.func, facts):
            spec = self.loader_spec(qualname)
            target = _literal(_call_argument(value, spec)) if spec else None
            if target is not None:
                found.add(target)
        return found

    def is_load(self, value: ast.AST, facts: StemFacts) -> bool:
        if not isinstance(value, ast.Call):
            return False
        return any(self.loader_spec(q) is not None or self.opaque(q) for q in self.qualnames(value.func, facts))

    def loader_containers(self, facts: StemFacts) -> set[str]:
        """Module-level names that loaded modules are stored in: reading one is a load."""

        if facts.containers is None:
            found = set()
            for node in ast.walk(facts.tree):
                if isinstance(node, ast.Assign) and self.is_load(node.value, facts):
                    found |= {
                        target.value.id
                        for target in node.targets
                        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name)
                    }
                if not isinstance(node, ast.Call):
                    continue
                if any(self.loader_spec(q) for q in self.qualnames(node.func, facts)):
                    found |= {
                        item.value.id for item in node.keywords if item.arg == "cache" and isinstance(item.value, ast.Name)
                    }
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "setdefault"
                    and isinstance(func.value, ast.Name)
                    and len(node.args) == 2
                    and self.is_load(node.args[1], facts)
                ):
                    found.add(func.value.id)
            facts.containers = found & set(facts.name_labels)
        return facts.containers

    def safe_loader(self, node: ast.expr, facts: StemFacts, depth: int = 0) -> bool:
        qualnames = self.qualnames(node, facts)
        if not qualnames or depth > 8:
            return False
        for qualname in qualnames:
            if qualname in YAML_SAFE_LOADERS:
                continue
            module, _, name = qualname.rpartition(".")
            if not self.is_core_module(module) and module != facts.stem:
                return False
            owner = self.facts(module)
            loader = owner.classes.get(name)
            if loader is None or not loader.bases or not all(
                self.safe_loader(base, owner, depth + 1) for base in loader.bases
            ):
                return False
        return True

    # -- re-exports ------------------------------------------------------------------

    def origins(self, stem: str, name: str, seen: frozenset[tuple[str, str]] = frozenset()) -> set[str]:
        """What a core stem's module-level ``name`` really is, when it is a re-export."""

        if (stem, name) in seen or not self.is_core_module(stem):
            return set()
        seen = seen | {(stem, name)}
        facts = self.facts(stem)
        found: set[str] = set()
        for module, imported in facts.providers.get(name, ()):
            if imported is not None and self.is_core_module(module):
                found |= self.origins(module, imported, seen)
            else:
                found.add(f"{module}.{imported}" if imported else module)
        value = facts.values.get(name)
        if isinstance(value, (ast.Name, ast.Attribute)):
            for qualname in self.qualnames(value, facts):
                head, _, rest = qualname.partition(".")
                if head == stem and rest:
                    found |= self.origins(stem, rest.split(".")[0], seen)
                elif self.is_core_module(head) and rest:
                    found |= self.origins(head, rest.split(".")[0], seen)
                elif head != stem:
                    found.add(qualname)
        found |= self.load_targets(value, facts) if value is not None else set()
        return found

    def relayed(self, stem: str, name: str, packet: bool) -> set[str]:
        return {f"{edge} via {stem}" for origin in self.origins(stem, name) if (edge := self.violation(origin, packet))}

    # -- scanning --------------------------------------------------------------------

    def import_targets(self, node: ast.Import | ast.ImportFrom, facts: StemFacts, packet: bool) -> set[str]:
        found = set()
        if isinstance(node, ast.Import):
            return {edge for alias in node.names if (edge := self.violation(alias.name, packet))}
        module = "." * node.level + (node.module or "")
        for alias in node.names:
            if node.level:
                found.add(f"{module}{alias.name}" if module.endswith(".") else f"{module}.{alias.name}")
            elif alias.name == "*":
                if self.violation(module, packet):
                    found.add(f"{module}.*")
                elif self.is_core_module(module):
                    for name in sorted(self.facts(module).providers):
                        found |= self.relayed(module, name, packet)
            elif f"{module}.{alias.name}" in YAML_LOADING:
                continue  # every use is checked where it is called
            elif edge := self.violation(f"{module}.{alias.name}", packet):
                found.add(edge)
            elif self.is_core_module(module):
                found |= self.relayed(module, alias.name, packet)
        return found

    def scan(self, nodes: Iterable[ast.AST], facts: StemFacts, packet: bool) -> set[str]:
        """Every edge these nodes make, at any nesting depth."""

        walked = [inner for node in nodes for inner in ast.walk(node)]
        parents = {id(child): node for node in walked for child in ast.iter_child_nodes(node)}
        containers = self.loader_containers(facts)
        exempt: set[int] = set()
        found: set[str] = set()
        for node in walked:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                found |= self.import_targets(node, facts, packet)
            elif isinstance(node, ast.Call):
                found |= self.call_targets(node, facts, packet, parents, containers, exempt)
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
                found |= self.subscript_targets(node, facts, packet, parents, containers)
        for node in walked:
            if isinstance(node, ast.Attribute) and node.attr in INTROSPECTION_ATTRIBUTES:
                found.add(f"attribute {node.attr}")
            if isinstance(node, ast.Name) and node.id in containers and not isinstance(node.ctx, ast.Store):
                if not self.container_use_is_read(node, parents, facts):
                    found.add(f"{_DYNAMIC} {facts.stem}.{node.id} used as a value")
            if not isinstance(node, (ast.Name, ast.Attribute)) or id(node) in exempt:
                continue
            parent = parents.get(id(node))
            if isinstance(parent, ast.Attribute) and parent.value is node:
                continue  # an attribute read; the whole chain is judged once
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                continue
            qualnames = self.qualnames(node, facts)
            for qualname in qualnames:
                head, _, rest = qualname.partition(".")
                if head == facts.stem:
                    continue  # inside its own stem the closure decides
                if edge := self.violation(qualname, packet):
                    found.add(edge)
                elif self.is_core_module(head) and rest:
                    found |= self.relayed(head, rest.split(".")[0], packet)
            if not (isinstance(parent, ast.Call) and parent.func is node):
                found |= {
                    f"{_DYNAMIC} {q} used as a value" for q in qualnames if self.loader_spec(q) or self.opaque(q)
                }
            if isinstance(node, ast.Name) and not _is_inert_use(node, parent):
                found |= {f"{module} used as a value" for module in facts.modules.get(node.id, ())}
        return found

    def container_use_is_read(self, node: ast.Name, parents: Mapping[int, ast.AST], facts: StemFacts) -> bool:
        parent = parents.get(id(node))
        if isinstance(parent, ast.Subscript) and parent.value is node:
            return True  # a read is resolved by its key; a write stores
        if isinstance(parent, ast.Compare) and node is not parent.left:
            return all(isinstance(op, (ast.In, ast.NotIn)) for op in parent.ops)
        if isinstance(parent, ast.Attribute) and parent.attr in {"get", "pop", "setdefault"}:
            return isinstance(parents.get(id(parent)), ast.Call)
        if isinstance(parent, ast.keyword) and parent.arg == "cache":
            call = parents.get(id(parent))
            return isinstance(call, ast.Call) and any(self.loader_spec(q) for q in self.qualnames(call.func, facts))
        return False

    @staticmethod
    def _suffix(node: ast.AST, parents: Mapping[int, ast.AST]) -> str:
        parent = parents.get(id(node))
        return f".{parent.attr}" if isinstance(parent, ast.Attribute) and parent.value is node else ""

    def _resolved(self, key: ast.expr | None, label: str, node: ast.AST, parents, packet: bool, bracket=False) -> set[str]:
        target = _literal(key)
        if target is None:
            return {f"{_DYNAMIC} {label}[{_text(key)}]" if bracket else f"{_DYNAMIC} {label}({_text(key)})"}
        edge = self.violation(target + self._suffix(node, parents), packet)
        return {edge} if edge else set()

    def subscript_targets(self, node: ast.Subscript, facts, packet, parents, containers) -> set[str]:
        if _SYS_MODULES in self.qualnames(node.value, facts):
            return self._resolved(node.slice, "sys.modules", node, parents, packet, bracket=True)
        if isinstance(node.value, ast.Name) and node.value.id in containers:
            return self._resolved(node.slice, f"{facts.stem}.{node.value.id}", node, parents, packet, bracket=True)
        return set()

    def call_targets(self, call: ast.Call, facts, packet, parents, containers, exempt) -> set[str]:
        qualnames = self.qualnames(call.func, facts)
        loading = qualnames & set(YAML_LOADING)
        if loading:
            exempt.add(id(call.func))
            loader = next((item.value for item in call.keywords if item.arg == "Loader"), None)
            loader = loader if loader is not None else (call.args[1] if len(call.args) > 1 else None)
            if loader is None or not self.safe_loader(loader, facts):
                return {f"{qualname} without a safe loader" for qualname in loading}
            return set()
        func = call.func
        key = call.args[0] if call.args else None
        if isinstance(func, ast.Attribute) and func.attr in {"get", "pop", "setdefault"}:
            if isinstance(func.value, ast.Name) and func.value.id in containers:
                return self._resolved(key, f"{facts.stem}.{func.value.id}", call, parents, packet, bracket=True)
            if _SYS_MODULES in self.qualnames(func.value, facts):
                return self._resolved(key, "sys.modules", call, parents, packet, bracket=True)
        found = set()
        for qualname in qualnames:
            spec = self.loader_spec(qualname)
            if spec is not None:
                argument = _call_argument(call, spec)
                found |= self._resolved(argument, qualname, call, parents, packet)
            elif self.opaque(qualname):
                arguments = ", ".join(_text(arg) for arg in (*call.args, *(item.value for item in call.keywords)))
                found.add(f"{_DYNAMIC} {qualname}({arguments})")
        return found

    # -- per stem --------------------------------------------------------------------

    def closure(
        self, facts: StemFacts, seeds: Iterable[str], engine: frozenset[str], stop: Iterable[str] = ()
    ) -> tuple[set[str], dict[str, set[str]]]:
        """Labels a set of names reaches inside its stem, and the engine names they reach."""

        stop = set(stop)
        labels: set[str] = set()
        engine_reached: dict[str, set[str]] = {}
        pending = [label for name in sorted(seeds) for label in sorted(facts.name_labels.get(name, ()))]
        while pending:
            label = pending.pop()
            if label in labels:
                continue
            labels.add(label)
            for name in sorted(_references(facts.units[label])):
                if name in engine and name in facts.name_labels:
                    engine_reached.setdefault(f"{facts.stem}.{name}", set()).add(label)
                elif name in facts.name_labels:
                    pending.extend(sorted(facts.name_labels[name] - labels - stop))
        return labels, engine_reached

    def stem_edges(self, stem: str) -> dict[Edge, set[str]]:
        """Edges of one stem, each with the top-level names (or ``<module>``) it was found in."""

        facts = self.facts(stem)
        split = self.membership.split.get(stem)
        found: dict[str, set[str]] = {}

        def add(targets: Iterable[str], label: str) -> None:
            for target in targets:
                found.setdefault(target, set()).add(label)

        if split is None:
            packet = stem == self.membership.packet_stem
            add(self.scan(facts.import_nodes, facts, packet), _MODULE_SCOPE)
            add(self.scan(facts.module_nodes, facts, packet), _MODULE_SCOPE)
            for label, nodes in facts.units.items():
                add(self.scan(nodes, facts, packet), label)
        else:
            core_labels, engine_reached = self.closure(facts, split.core, split.engine)
            seeds = {label for name in split.packet for label in facts.name_labels.get(name, ())}
            packet_labels, _ = self.closure(facts, split.packet, split.engine)
            shared, _ = self.closure(facts, split.core - split.packet, split.engine, stop=seeds)
            permitted = seeds | (packet_labels - shared)
            for target, labels in engine_reached.items():
                for label in labels:
                    add({target}, label)
            for label in sorted(core_labels):
                add(self.scan(facts.units[label], facts, label in permitted), label)
            for statement in facts.star_imports:  # cannot be attributed, so it counts against the core
                add(self.import_targets(statement, facts, False), _MODULE_SCOPE)
        return {(stem, target): labels for target, labels in found.items()}

    def edges(self) -> dict[Edge, set[str]]:
        found: dict[Edge, set[str]] = {}
        for stem in self.membership.checked(self.siblings):
            found.update(self.stem_edges(stem))
        return found



def directory_analysis(directory: Path, membership: Membership) -> TreeAnalysis:
    siblings = {path.stem for path in directory.glob("*.py")}
    return TreeAnalysis(siblings, lambda stem: (directory / f"{stem}.py").read_text(encoding="utf-8"), membership)


def analyse_sources(sources: Mapping[str, str], membership: Membership) -> dict[Edge, set[str]]:
    return TreeAnalysis(sources, sources.__getitem__, membership).edges()


@functools.cache
def tree_analysis(relative: str) -> TreeAnalysis:
    return directory_analysis(REPO_ROOT / relative, MEMBERSHIP)


@functools.cache
def tree_edges(relative: str) -> dict[Edge, set[str]]:
    return tree_analysis(relative).edges()


def membership_gaps(analysis: TreeAnalysis, whole: Iterable[str], split: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Members the tree no longer has: a stem that is gone, or a core name its stem no longer defines."""

    gaps = [stem for stem in (*whole, *split) if stem not in analysis.siblings]
    for stem, parts in split.items():
        if stem in analysis.siblings:
            labels = analysis.facts(stem).name_labels
            gaps += [f"{stem}.{name}" for name in parts["core"] if name not in labels]
    return gaps


# ---------------------------------------------------------------------------------------
# The baseline file
# ---------------------------------------------------------------------------------------


class BaselineInvalid(ValueError):
    """The baseline file is not in its one accepted layout."""


def entry_digest(entry: Edge) -> str:
    return hashlib.sha256("\x1f".join(entry).encode("utf-8")).hexdigest()[:16]


def render_baseline(entries: Iterable[Edge], basis: str = BASIS_COMMIT) -> str:
    lines = [json.dumps(list(entry), ensure_ascii=True) for entry in entries]
    body = ",\n".join(f"    {line}" for line in lines)
    edges = f"[\n{body}\n  ]" if lines else "[]"
    return (
        "{\n"
        f'  "format": {json.dumps(BASELINE_FORMAT)},\n'
        f'  "version": {BASELINE_FORMAT_VERSION},\n'
        f'  "basis": {json.dumps(basis)},\n'
        f'  "edges": {edges}\n'
        "}\n"
    )


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise BaselineInvalid(f"duplicate key in {keys}")
    return dict(pairs)


def parse_baseline(text: str, basis: str = BASIS_COMMIT, version: int = BASELINE_FORMAT_VERSION) -> tuple[Edge, ...]:
    """Entries of a baseline file, which must be in the layout ``version`` and name ``basis``."""

    if version != BASELINE_FORMAT_VERSION:
        raise BaselineInvalid(f"format version {version!r} is not the version {BASELINE_FORMAT_VERSION} read here")
    try:
        document = json.loads(text, object_pairs_hook=_unique_keys)
    except json.JSONDecodeError as error:
        raise BaselineInvalid(f"not JSON: {error}") from error
    if not isinstance(document, dict) or set(document) != {"format", "version", "basis", "edges"}:
        raise BaselineInvalid("expected exactly the keys format, version, basis and edges")
    if document["format"] != BASELINE_FORMAT or document["version"] != version:
        raise BaselineInvalid(f"format {document['format']!r} version {document['version']!r} is not version {version}")
    if document["basis"] != basis:
        raise BaselineInvalid(f"basis {document['basis']!r} is not {basis!r}")
    edges = document["edges"]
    if not isinstance(edges, list) or not all(
        isinstance(entry, list) and len(entry) == 2 and all(isinstance(part, str) and part for part in entry)
        for entry in edges
    ):
        raise BaselineInvalid("edges must be a list of [stem, target] string pairs")
    entries = tuple(tuple(entry) for entry in edges)
    if list(entries) != sorted(set(entries)):
        raise BaselineInvalid("edges must be sorted and unique")
    if text != render_baseline(entries, basis):
        raise BaselineInvalid("layout differs from the one accepted layout (indentation, spacing, final newline)")
    return entries  # type: ignore[return-value]


def frozen_reference_failures(entries: Iterable[Edge], ceiling: int, digests: frozenset[str]) -> list[str]:
    entries = list(entries)
    failures = []
    if len(entries) > ceiling:
        failures.append(f"{len(entries)} entries exceed the ceiling of {ceiling} written in {MODULE_RELATIVE}")
    for entry in entries:
        if entry_digest(entry) not in digests:
            failures.append(f"{list(entry)} is not an edge frozen at {BASIS_COMMIT[:12]}; entries cannot be added")
    return failures


def ratchet_failures(found: Mapping[Edge, set[str]], entries: Iterable[Edge], tree: str) -> list[str]:
    entries = set(entries)
    failures = [
        f"{tree}: new edge out of the verification core: {stem} -> {target} (in {', '.join(sorted(found[edge]))}). "
        f"Remove it or keep that code engine-side; {BASELINE_RELATIVE} only shrinks."
        for edge in sorted(set(found) - entries)
        for stem, target in [edge]
    ]
    failures += [
        f"{tree}: {stem} -> {target} is no longer in the code. Delete this entry from {BASELINE_RELATIVE} "
        f"and lower BASELINE_CEILING in {MODULE_RELATIVE}."
        for stem, target in sorted(entries - set(found))
    ]
    return failures


def tree_differences(first: Iterable[Edge], second: Iterable[Edge], names: tuple[str, str] = TREES) -> list[str]:
    first, second = set(first), set(second)
    return [f"only in {names[0]}: {list(edge)}" for edge in sorted(first - second)] + [
        f"only in {names[1]}: {list(edge)}" for edge in sorted(second - first)
    ]


# ---------------------------------------------------------------------------------------
# History: the basis commit and the default branch
# ---------------------------------------------------------------------------------------


class HistoryUnavailable(RuntimeError):
    """What a history check needs is not in this checkout."""


def _git_in(repo: Path, *args: str, stdin: bytes | None = None) -> bytes | None:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        completed = subprocess.run(
            ["git", *args], cwd=repo, input=stdin, capture_output=True, timeout=60, check=False, env=environment
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def require_repository(repo: Path) -> None:
    """History checks run only where ``repo`` is itself the top of a git checkout."""

    top = _git_in(repo, "rev-parse", "--show-toplevel")
    if top is None:
        raise HistoryUnavailable(f"{repo} is not inside a git checkout")
    found = Path(top.decode("utf-8").strip()).resolve()
    if found != repo.resolve():
        raise HistoryUnavailable(f"the git checkout here is {found}, not {repo.resolve()}")


def git_blobs(repo: Path, commit: str, paths: list[str]) -> dict[str, str | None]:
    output = _git_in(repo, "cat-file", "--batch", stdin="".join(f"{commit}:{path}\n" for path in paths).encode("utf-8"))
    if output is None:
        raise HistoryUnavailable(f"git cat-file failed at {commit}")
    blobs: dict[str, str | None] = {}
    offset = 0
    for path in paths:
        header_end = output.index(b"\n", offset)
        header = output[offset:header_end].split()
        if header[-1] == b"missing":
            blobs[path], offset = None, header_end + 1
            continue
        size = int(header[2])
        blobs[path] = output[header_end + 1 : header_end + 1 + size].decode("utf-8")
        offset = header_end + 1 + size + 1
    return blobs


def git_tree_analysis(repo: Path, commit: str, relative: str, membership: Membership) -> TreeAnalysis:
    listing = _git_in(repo, "ls-tree", "--name-only", f"{commit}:{relative}")
    if listing is None:
        raise HistoryUnavailable(f"{relative} is not a tree at {commit[:12]}")
    siblings = sorted(name[:-3] for name in listing.decode("utf-8").splitlines() if name.endswith(".py"))
    blobs = git_blobs(repo, commit, [f"{relative}/{stem}.py" for stem in siblings])
    return TreeAnalysis(siblings, lambda stem: blobs[f"{relative}/{stem}.py"] or "", membership)


@dataclass
class Definitions:
    """The module-level names, definitions and imports of a copy of this module, read without running it."""

    constants: dict[str, ast.expr]
    functions: dict[str, str]
    imports: list[str]

    @classmethod
    def read(cls, source: str) -> Definitions:
        constants: dict[str, ast.expr] = {}
        functions: dict[str, str] = {}
        imports: list[str] = []
        other: list[str] = []
        for statement in ast.parse(source).body:
            if isinstance(statement, (ast.Assign, ast.AnnAssign)) and statement.value is not None:
                targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                for name in (name for target in targets for name in _bound_names(target)):
                    constants[name] = statement.value
            elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                functions[statement.name] = ast.dump(statement)
            elif isinstance(statement, (ast.Import, ast.ImportFrom)):
                imports.append(ast.dump(statement))
            else:
                other.append(ast.dump(statement))
        functions["<module statements>"] = "\n".join(other)
        return cls(constants, functions, sorted(imports))

    def value(self, name: str) -> Any:
        """The literal value of a constant, or ``None`` when it is missing or not a literal."""

        node = self.constants.get(name)
        if node is None:
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "frozenset":
            node = node.args[0] if node.args else ast.Set(elts=[])
            try:
                return frozenset(ast.literal_eval(node))
            except ValueError:
                return None
        try:
            return ast.literal_eval(node)
        except ValueError:
            return None

    def text(self, name: str) -> str:
        value = self.value(name)
        return repr(value) if value is not None else ast.unparse(self.constants[name])


def classification_failures(definitions: Definitions) -> list[str]:
    policy = definitions.value("CONSTANT_POLICY")
    if not isinstance(policy, dict):
        return ["CONSTANT_POLICY is missing or not a literal dict"]
    failures = [
        f"module constant {name} is not classified in CONSTANT_POLICY"
        for name in sorted(set(definitions.constants) - set(policy))
    ]
    failures += [f"CONSTANT_POLICY classifies {name}, which is not defined" for name in sorted(set(policy) - set(definitions.constants))]
    failures += [f"CONSTANT_POLICY gives {name} the unknown kind {kind!r}" for name, kind in sorted(policy.items()) if kind not in CONSTANT_KINDS]
    return failures


def _members(value: Any) -> set:
    return set(value.items()) if isinstance(value, dict) else set(value)


def constant_failures(kind: str, name: str, old: Definitions, new: Definitions, defined: Callable[[str, str | None], bool]) -> list[str]:
    if kind == "same":
        old_text, new_text = old.text(name), new.text(name)
        return [] if old_text == new_text else [f"{name} changed from {old_text[:100]} to {new_text[:100]}"]
    before, after = old.value(name), new.value(name)
    if before is None or after is None:
        return [f"{name} cannot be read as a literal in both copies"]
    if kind == "ceiling":
        return [f"{name} rose from {before} to {after}"] if after > before else []
    if kind == "subset":
        gained = _members(after) - _members(before)
        return [f"{name} gained {sorted(map(str, gained))}"] if gained else []
    if kind == "superset":
        lost = _members(before) - _members(after)
        return [f"{name} lost {sorted(map(str, lost))}"] if lost else []
    prefix = new.value("CORE_PREFIX") or CORE_PREFIX
    if kind == "whole":
        return [
            f"{stem} left the core while it still exists"
            for stem in sorted(set(before) - set(after))
            if not stem.startswith(prefix) and defined(stem, None)
        ]
    whole = set(new.value("WHOLE_CORE_STEMS") or ())
    failures = []
    for stem, parts in sorted(before.items()):
        if stem in whole or stem.startswith(prefix):
            continue
        kept = after.get(stem, {})
        failures += [
            f"{stem}.{member} left the core while {stem} still defines it"
            for member in sorted(set(parts.get("core", ())) - set(kept.get("core", ())))
            if defined(stem, member)
        ]
        if gained := set(kept.get("packet", ())) - set(parts.get("packet", ())):
            failures.append(f"{stem} packet names gained {sorted(gained)}")
    return failures


def loosening_report(
    old_source: str, new_source: str, old_baseline: str | None, new_baseline: str, defined: Callable[[str, str | None], bool]
) -> tuple[list[str], list[str]]:
    """Failures where the branch loosened anything since the default branch's copy, and changes to review."""

    old, new = Definitions.read(old_source), Definitions.read(new_source)
    failures = classification_failures(new)
    notes: list[str] = []
    old_policy = old.value("CONSTANT_POLICY")
    if not isinstance(old_policy, dict):
        failures.append("the default branch's copy has no readable CONSTANT_POLICY to compare with")
        old_policy = {}
    new_policy = new.value("CONSTANT_POLICY") or {}
    for name, kind in sorted(old_policy.items()):
        if kind == "free":
            continue
        if name not in new.constants:
            failures.append(f"{name} ({kind}) was removed")
        elif new_policy.get(name) != kind:
            failures.append(f"{name} was classified {kind!r} and is now {new_policy.get(name)!r}")
        else:
            failures += constant_failures(kind, name, old, new, defined)
    notes += [f"new constant {name} ({new_policy[name]})" for name in sorted(set(new_policy) - set(old_policy))]
    for name in sorted(set(old.functions) | set(new.functions)):
        if old.functions.get(name) != new.functions.get(name):
            state = "added" if name not in old.functions else "removed" if name not in new.functions else "changed"
            notes.append(f"analyser changed since the default branch, needs review: {name} ({state})")
    if old.imports != new.imports:
        notes.append("analyser changed since the default branch, needs review: module imports")
    try:
        old_entries = parse_baseline(old_baseline or "", old.value("BASIS_COMMIT"), old.value("BASELINE_FORMAT_VERSION"))
    except BaselineInvalid as error:
        failures.append(f"the default branch's baseline cannot be read the way its own module describes it: {error}")
        return failures, notes
    try:
        new_entries = parse_baseline(new_baseline, new.value("BASIS_COMMIT"), new.value("BASELINE_FORMAT_VERSION"))
    except BaselineInvalid as error:
        failures.append(f"this branch's baseline cannot be read the way this module describes it: {error}")
        return failures, notes
    if gained := sorted(set(new_entries) - set(old_entries)):
        failures.append(f"the baseline gained entries: {[list(entry) for entry in gained]}")
    return failures, notes


def basis_failures(repo: Path, source: str, baseline_text: str) -> list[str]:
    """Baseline entries that are not edges of the basis commit's tree. Needs the basis in history."""

    require_repository(repo)
    definitions = Definitions.read(source)
    basis = definitions.value("BASIS_COMMIT")
    if not isinstance(basis, str) or _git_in(repo, "cat-file", "-e", f"{basis}^{{commit}}") is None:
        raise HistoryUnavailable(f"basis {basis!r} is not in this checkout's history (a shallow clone has none)")
    entries = parse_baseline(baseline_text, basis, definitions.value("BASELINE_FORMAT_VERSION"))
    membership = membership_from(definitions.value("WHOLE_CORE_STEMS") or (), definitions.value("SPLIT_STEMS") or {})
    trees = definitions.value("TREES") or TREES
    edges = git_tree_analysis(repo, basis, trees[0], membership).edges()
    return [f"{list(entry)} is not an edge of the basis tree {basis[:12]}" for entry in entries if entry not in edges]


def default_branch_report(repo: Path, ref: str, source: str, baseline_text: str) -> tuple[list[str], list[str]]:
    """Compare this module and the baseline with their copies where the branch left ``ref``."""

    require_repository(repo)
    full = _git_in(repo, "rev-parse", "--symbolic-full-name", ref)
    if full is None:
        raise HistoryUnavailable(f"{ref} does not resolve in this checkout")
    full_name = full.decode("utf-8").strip()
    if not full_name.startswith("refs/remotes/"):
        return [f"{ref} is {full_name or 'a commit'}, not a remote-tracking reference: comparing with it proves nothing"], []
    merge_base = _git_in(repo, "merge-base", "HEAD", ref)
    if merge_base is None:
        raise HistoryUnavailable(f"no merge base with {ref} (a shallow clone has none)")
    base = merge_base.decode("ascii").strip()
    blobs = git_blobs(repo, base, [MODULE_RELATIVE, BASELINE_RELATIVE])
    if blobs[MODULE_RELATIVE] is None:
        raise HistoryUnavailable(f"{ref} has no {MODULE_RELATIVE} at the merge base {base[:12]}")
    definitions = Definitions.read(source)
    membership = membership_from(definitions.value("WHOLE_CORE_STEMS") or (), definitions.value("SPLIT_STEMS") or {})
    trees = definitions.value("TREES") or TREES
    analysis = directory_analysis(repo / trees[0], membership)

    def defined(stem: str, name: str | None) -> bool:
        if stem not in analysis.siblings:
            return False
        return name is None or name in analysis.facts(stem).name_labels

    return loosening_report(blobs[MODULE_RELATIVE], source, blobs[BASELINE_RELATIVE], baseline_text, defined)


def main(argv: list[str] | None = None, repo: Path = REPO_ROOT) -> int:
    """The reviewer's check with history. It fails, never skips, when something it needs is missing."""

    parser = argparse.ArgumentParser(
        prog="python -m tests.test_core_layering",
        description="Compare the core layering guard and its baseline with the basis commit and the default branch.",
    )
    parser.add_argument("--verify-against", required=True, metavar="REF", help="a remote-tracking ref, e.g. origin/main")
    arguments = parser.parse_args(argv)
    try:
        source = (repo / MODULE_RELATIVE).read_text(encoding="utf-8")
        baseline_text = (repo / BASELINE_RELATIVE).read_text(encoding="utf-8")
        failures = basis_failures(repo, source, baseline_text)
        more, notes = default_branch_report(repo, arguments.verify_against, source, baseline_text)
    except (HistoryUnavailable, BaselineInvalid, OSError) as error:
        print(f"cannot verify: {error}", file=sys.stderr)
        return 1
    failures += more
    for note in notes:
        print(f"needs review: {note}")
    for failure in failures:
        print(f"FAIL: {failure}", file=sys.stderr)
    print(f"{len(failures)} failure(s), {len(notes)} change(s) to review")
    return 1 if failures else 0


# ---------------------------------------------------------------------------------------
# Nothing here writes outside a test's own tmp_path
# ---------------------------------------------------------------------------------------

_WRITE_METHODS = frozenset({"chmod", "mkdir", "rmdir", "touch", "truncate", "unlink", "write_bytes", "write_text"})
_WRITE_METHODS_TO = frozenset({"hardlink_to", "rename", "symlink_to"})
_WRITE_FUNCTIONS = ("os.", "shutil.", "subprocess.", "tempfile.", "yaml.")


def _mentions(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(inner, ast.Name) and inner.id in names for inner in ast.walk(node))


def _taint(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    tainted = {"tmp_path"}
    changed = True
    while changed:
        changed = False
        for node in ast.walk(function):
            pairs = []
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                pairs = [(target, node.value) for target in targets]
            elif isinstance(node, (ast.For, ast.comprehension)):
                pairs = [(node.target, node.iter)]
            elif isinstance(node, ast.withitem) and node.optional_vars is not None:
                pairs = [(node.optional_vars, node.context_expr)]
            elif isinstance(node, ast.NamedExpr):
                pairs = [(node.target, node.value)]
            for target, value in pairs:
                if _mentions(value, tainted):
                    new = set(_bound_names(target)) - tainted
                    if new:
                        tainted |= new
                        changed = True
    return tainted


def _write_targets(node: ast.AST) -> list[ast.expr] | None:
    """What a call writes to, or None when it writes nothing. An empty list means: anything."""

    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if isinstance(func, ast.Name) and func.id == "open":
        mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
        text = _literal(mode)
        return None if mode is None or (text is not None and not set(text) & set("wax+")) else node.args[:1]
    if isinstance(func, ast.Name) and func.id == "_git_in":
        command = _literal(node.args[1]) if len(node.args) > 1 else None
        return None if command in READ_ONLY_GIT else node.args[:1]
    if not isinstance(func, ast.Attribute):
        return None
    dotted = ast.unparse(func)
    if dotted.startswith(("shutil.copy", "shutil.move")):
        return node.args[1:2] or [node]
    if dotted == "json.dump" or (
        dotted.startswith(_WRITE_FUNCTIONS) and not dotted.startswith(("os.environ", "os.path.", "os.fspath", "os.sep"))
    ):
        return list(node.args)
    if func.attr == "open":
        mode = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "mode"), None)
        text = _literal(mode)
        return None if mode is None or (text is not None and not set(text) & set("wax+")) else [func.value]
    if func.attr in _WRITE_METHODS:
        return [func.value]
    if func.attr in _WRITE_METHODS_TO:
        return [func.value, *node.args[:1]]
    if func.attr == "replace" and len(node.args) == 1:  # Path.replace(target); str.replace takes two
        return [func.value, node.args[0]]
    return None


def writer_findings(tree: ast.Module) -> list[str]:
    """Writes outside a ``tmp_path`` test, or to something not derived from its ``tmp_path``."""

    findings = []
    for statement in tree.body:
        tainted: set[str] = set()
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if statement.name == "_git_in":
                continue  # the one subprocess call; every call of it is judged here instead
            if "tmp_path" in _parameters(statement)[1]:
                tainted = _taint(statement)
        for node in ast.walk(statement):
            targets = _write_targets(node)
            if targets is None:
                continue
            if not targets or not all(_mentions(target, tainted) for target in targets):
                findings.append(f"line {node.lineno}: {_text(node)}")
    return findings


# ---------------------------------------------------------------------------------------
# The guard on the real trees
# ---------------------------------------------------------------------------------------


@functools.cache
def baseline_entries() -> tuple[Edge, ...]:
    return parse_baseline(BASELINE_PATH.read_text(encoding="utf-8"))


def test_baseline_file_is_in_its_one_layout():
    assert baseline_entries() == parse_baseline(render_baseline(baseline_entries()))


def test_baseline_stays_within_the_frozen_reference():
    assert BASELINE_CEILING <= len(FROZEN_ENTRY_DIGESTS)
    assert frozen_reference_failures(baseline_entries(), BASELINE_CEILING, FROZEN_ENTRY_DIGESTS) == []


@pytest.mark.parametrize("tree", TREES)
def test_core_imports_match_the_baseline(tree):
    failures = ratchet_failures(tree_edges(tree), baseline_entries(), tree)
    assert not failures, "\n".join(failures)


def test_both_trees_have_the_same_core_imports():
    differences = tree_differences(tree_edges(TREES[0]), tree_edges(TREES[1]))
    assert not differences, "\n".join(differences)


@pytest.mark.parametrize("tree", TREES)
def test_membership_names_exist(tree):
    gaps = membership_gaps(tree_analysis(tree), WHOLE_CORE_STEMS, SPLIT_STEMS)
    assert not gaps, (
        f"core members no longer defined: {gaps}. A name that moved to a {CORE_PREFIX}* stem leaves "
        "SPLIT_STEMS; a stem that is gone leaves its list."
    )


def test_membership_is_consistent():
    assert not set(WHOLE_CORE_STEMS) & set(SPLIT_STEMS)
    assert not any(stem.startswith(CORE_PREFIX) for stem in SPLIT_STEMS)
    for stem, parts in SPLIT_STEMS.items():
        assert set(parts) == {"core", "engine", "packet"}, stem
        assert not set(parts["core"]) & set(parts["engine"]), stem
        assert set(parts["packet"]) <= set(parts["core"]), stem


def test_membership_matches_its_pin():
    """Taking a stem or name out of the core needs this pin changed too: a second, visible edit."""

    assert membership_pin(WHOLE_CORE_STEMS, SPLIT_STEMS) == (CORE_MEMBER_COUNT, MEMBERSHIP_DIGEST)


def test_every_vectored_stem_is_placed():
    vectored = {path.name.removesuffix(".cases.py") for path in (REPO_ROOT / "tests/fixtures/core-conformance").glob("*.cases.py")}
    assert vectored, "no conformance vectors found"
    assert not vectored - set(WHOLE_CORE_STEMS) - set(SPLIT_STEMS) - set(ENGINE_SIDE_VECTORED_STEMS)


def test_the_paths_name_this_module_and_its_baseline():
    """The history checks find the default branch's copies by these paths; they must be the real ones."""

    assert Path(__file__).resolve() == (REPO_ROOT / MODULE_RELATIVE).resolve()
    assert BASELINE_PATH.is_file() and SOURCE_TREE == TREES[0]


def test_every_module_constant_is_classified():
    assert classification_failures(Definitions.read(Path(__file__).read_text(encoding="utf-8"))) == []


def _history(check: Callable[[], Any]) -> Any:
    try:
        return check()
    except HistoryUnavailable as reason:
        pytest.skip(f"{reason}; run `python -m tests.test_core_layering --verify-against {DEFAULT_REF}` with history")


def test_baseline_entries_are_edges_of_the_basis_tree():
    source = Path(__file__).read_text(encoding="utf-8")
    failures = _history(lambda: basis_failures(REPO_ROOT, source, BASELINE_PATH.read_text(encoding="utf-8")))
    assert not failures, "\n".join(failures)


def test_nothing_loosened_since_the_default_branch():
    source = Path(__file__).read_text(encoding="utf-8")
    report = _history(lambda: default_branch_report(REPO_ROOT, DEFAULT_REF, source, BASELINE_PATH.read_text(encoding="utf-8")))
    assert not report[0], "\n".join(report[0])


def test_nothing_writes_the_baseline():
    """Nothing here writes outside a test's tmp_path, and no other module names the baseline."""

    own = Path(__file__).resolve()
    assert writer_findings(ast.parse(own.read_text(encoding="utf-8"))) == []
    needle = Path(BASELINE_RELATIVE).parent.name
    roots = [REPO_ROOT / "tests", REPO_ROOT / "tools", REPO_ROOT / "src"]
    others = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for root in roots
        for path in (root.glob("*.py") if root.name == "tests" else root.rglob("*.py"))
        if path.resolve() != own and needle in path.read_text(encoding="utf-8")
    )
    assert others == []


# ---------------------------------------------------------------------------------------
# Self-tests: each mechanism goes red on a synthetic tree, and stays green without the change
# ---------------------------------------------------------------------------------------

LOADER_SOURCE = "def load_workspace_module(script_dir, stem, *, cache=None):\n    return None\n"
LOADER_IMPORT = "from pathlib import Path\nfrom _workspace_module_loader import load_workspace_module\n"
LOADER_EDGE = "_workspace_module_loader.load_workspace_module"


def synthetic(split=None, **extra) -> Membership:
    return membership_from(["_core_a", "_core_b"], split or {}, **extra)


def edges_of(sources: Mapping[str, str], membership: Membership | None = None) -> set[Edge]:
    tree = {"_workspace_module_loader": LOADER_SOURCE, "_engine": "X = 1\n", **sources}
    return set(analyse_sources(tree, membership or synthetic()))


def targets_of(source: str, stem: str = "_core_a", **others: str) -> set[str]:
    return {target for owner, target in edges_of({stem: source, **others}) if owner == stem}


def test_self_sibling_imports_are_edges():
    assert targets_of("import json\n") == set()
    assert targets_of("from _engine import X\n") == {"_engine.X"}
    assert targets_of("import _engine\n") == {"_engine"}
    assert targets_of("import _engine\ndef f():\n    return _engine.X\n") == {"_engine", "_engine.X"}


def test_self_imports_at_any_depth_are_seen():
    assert targets_of("def outer():\n    def inner():\n        return 1\n    return inner\n") == set()
    nested = "def outer():\n    def inner():\n        import _engine\n        return _engine.X\n    return inner\n"
    assert targets_of(nested) == {"_engine", "_engine.X"}
    assert targets_of("class K:\n    def m(self):\n        from _engine import X\n        return X\n") == {"_engine.X"}


COMPOUND_WRAPPERS = (
    "if True:\n{body}",
    "while False:\n{body}",
    "for _ in ():\n{body}",
    "import contextlib\nwith contextlib.nullcontext():\n{body}",
    "try:\n{body}except ImportError:\n    pass\n",
    "try:\n    pass\nexcept ImportError:\n{body}",
    "try:\n    pass\nexcept ImportError:\n    pass\nelse:\n{body}",
    "try:\n    pass\nfinally:\n{body}",
    "if False:\n    pass\nelse:\n{body}",
)


@pytest.mark.parametrize("wrapper", COMPOUND_WRAPPERS)
def test_self_definitions_inside_module_level_compound_statements_are_core_names(wrapper):
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    body = "    def pure():\n        import _engine\n        return 1\n"
    assert edges_of({"_mixed": wrapper.format(body=body)}, membership) == {("_mixed", "_engine")}
    elsewhere = "    def other():\n        import _engine\n        return 1\n"
    assert edges_of({"_mixed": wrapper.format(body=elsewhere) + "def pure():\n    return 1\n"}, membership) == set()


def test_self_refactoring_inside_the_core_changes_nothing():
    before = targets_of("from _engine import X\ndef f():\n    return X\n")
    assert before == targets_of("def f():\n    from _engine import X\n    return X\n") == {"_engine.X"}
    membership = synthetic(split={"_mixed": {"core": ("qualify",), "engine": (), "packet": ()}})
    whole = "from _engine import X\ndef qualify(record):\n    return X + record\n"
    extracted = "from _engine import X\ndef _observed(record):\n    return X + record\ndef qualify(record):\n    return _observed(record)\n"
    assert edges_of({"_mixed": whole}, membership) == edges_of({"_mixed": extracted}, membership) == {("_mixed", "_engine.X")}


def test_self_dynamic_loads_resolve_or_fail():
    head = "import importlib\ndef f(name):\n    return "
    importlib_edges = {"importlib", "importlib.import_module"}
    assert targets_of(head + "importlib.import_module('json')\n") == importlib_edges
    assert targets_of(head + "importlib.import_module('_engine')\n") == importlib_edges | {"_engine"}
    assert targets_of(head + "importlib.import_module(name)\n") == importlib_edges | {
        "<dynamic> importlib.import_module(name)"
    }
    assert targets_of(head + "importlib.__import__('_engine')\n") == {
        "importlib",
        "importlib.__import__",
        "attribute __import__",
        "_engine",
    }
    aliased = "from importlib import import_module as im\ndef f():\n    return im(name='_engine')\n"
    assert targets_of(aliased) == {"importlib.import_module", "_engine"}
    assert targets_of("def f():\n    return __import__('_engine')\n") == {"builtins.__import__", "_engine"}
    assert targets_of("import runpy\ndef f():\n    return runpy.run_module('_engine')\n") == {
        "runpy",
        "runpy.run_module",
        "_engine",
    }
    modules = "import sys\ndef f(k):\n    return sys.modules[k], sys.modules.pop('_engine'), sys.modules.setdefault('_other', 1)\n"
    assert targets_of(modules) == {"sys.modules", "<dynamic> sys.modules[k]", "_engine", "_other"}


def test_self_workspace_loader_calls_resolve_or_fail():
    assert targets_of(LOADER_IMPORT) == {LOADER_EDGE}
    literal = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), '_engine')\n"
    assert targets_of(literal) == {LOADER_EDGE, "_engine"}
    keyword = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), stem='_core_b')\n"
    assert targets_of(keyword, _core_b="") == {LOADER_EDGE}
    computed = LOADER_IMPORT + "def f(s):\n    return load_workspace_module(Path('.'), s)\n"
    assert targets_of(computed) == {LOADER_EDGE, "<dynamic> _workspace_module_loader.load_workspace_module(s)"}
    attribute = LOADER_IMPORT + "def f():\n    return load_workspace_module(Path('.'), '_engine').X\n"
    assert targets_of(attribute) == {LOADER_EDGE, "_engine.X"}
    bound = LOADER_IMPORT + "ENGINE = load_workspace_module(Path('.'), '_engine')\ndef f():\n    return ENGINE.Y\n"
    assert targets_of(bound) == {LOADER_EDGE, "_engine", "_engine.Y"}
    assert "_engine used as a value" in targets_of(bound + "def g(apply):\n    return apply(ENGINE)\n")


WRAPPER = (
    LOADER_IMPORT + "_CACHE = {}\n"
    "def sibling(name):\n"
    "    if name not in _CACHE:\n"
    "        _CACHE[name] = load_workspace_module(Path('.'), name)\n"
    "    return _CACHE[name]\n"
)


def test_self_loader_wrappers_are_loaders_wherever_they_are_defined():
    base = edges_of({"_core_b": WRAPPER})
    assert ("_core_b", "<dynamic> _workspace_module_loader.load_workspace_module(name)") in base
    cases = {
        "def f():\n    return sibling('_engine')\n": {("_core_b", "_engine")},
        "def f():\n    return sibling('_engine').X\n": {("_core_b", "_engine.X")},
        "def f():\n    return sibling('_core_a')\n": set(),
        "def f(x):\n    y = x\n    return sibling(y)\n": {("_core_b", "<dynamic> _core_b.sibling(y)")},
        "def f(apply):\n    return apply(sibling)\n": {("_core_b", "<dynamic> _core_b.sibling used as a value")},
    }
    for addition, expected in cases.items():
        assert edges_of({"_core_b": WRAPPER + addition, "_core_a": ""}) - base == expected, addition
    imported = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": imported}) - base == {("_core_a", "_engine")}
    chained = "from _core_b import sibling\ndef again(stem):\n    return sibling(stem)\ndef g():\n    return again('_engine')\n"
    assert edges_of({"_core_b": WRAPPER, "_core_a": chained}) - base == {
        ("_core_a", "<dynamic> _core_b.sibling(stem)"),
        ("_core_a", "_engine"),
    }


def test_self_a_core_function_that_loads_what_its_caller_cannot_name_is_opaque():
    rebinding = WRAPPER.replace("    if name not", "    name = name.strip()\n    if name not")
    caller = "from _core_b import sibling\ndef g():\n    return sibling('_engine')\n"
    assert ("_core_a", "_engine") in edges_of({"_core_b": WRAPPER, "_core_a": caller})
    found = edges_of({"_core_b": rebinding, "_core_a": caller})
    assert ("_core_a", "<dynamic> _core_b.sibling('_engine')") in found
    other = caller.replace("'_engine'", "'_other'")
    assert edges_of({"_core_b": rebinding, "_core_a": other}) != found
    runner = {"_core_b": "def run(text):\n    exec(text)\n", "_core_a": "from _core_b import run\ndef f():\n    run('x')\n"}
    assert edges_of(runner) == {("_core_b", "builtins.exec"), ("_core_a", "<dynamic> _core_b.run('x')")}
    assert targets_of("def helper(x):\n    return x\ndef g():\n    return helper('_engine')\n") == set()


def test_self_reading_a_loader_cache_is_a_load():
    base = edges_of({"_core_b": WRAPPER})
    assert ("_core_b", "<dynamic> _core_b._CACHE[name]") in base
    cases = {
        "def f():\n    return _CACHE['_engine'].X\n": {("_core_b", "_engine.X")},
        "def f():\n    return _CACHE.get('_other')\n": {("_core_b", "_other")},
        "def f(k):\n    return _CACHE[k]\n": {("_core_b", "<dynamic> _core_b._CACHE[k]")},
        "def f():\n    return list(_CACHE)\n": {("_core_b", "<dynamic> _core_b._CACHE used as a value")},
    }
    for addition, expected in cases.items():
        assert edges_of({"_core_b": WRAPPER + addition}) - base == expected, addition
    keyword = (
        LOADER_IMPORT + "_MODULES = {}\n"
        "def f():\n    return load_workspace_module(Path('.'), '_engine', cache=_MODULES)\n"
        "def g():\n    return _MODULES['_other'].Y\n"
    )
    assert targets_of(keyword) == {LOADER_EDGE, "_engine", "_other.Y"}


LOADER_MODULE_CASES = (
    "_imp", "_pickle", "annotationlib", "builtins", "code", "codeop", "copyreg", "ctypes", "gc", "imp",
    "importlib", "marshal", "multiprocessing", "pickle", "pkgutil", "pydoc", "runpy", "shelve", "timeit", "zipimport",
)
LOADER_NAME_CASES = {
    "import sys\ndef f():\n    return sys.modules\n": "sys.modules",
    "import sys\ndef f():\n    return sys.meta_path\n": "sys.meta_path",
    "import sys\ndef f():\n    return sys.path_hooks\n": "sys.path_hooks",
    "import sys\ndef f():\n    return sys.path_importer_cache\n": "sys.path_importer_cache",
    "import sys\ndef f():\n    sys.path.insert(0, 'x')\n": "sys.path",
    "import sys\ndef f():\n    return sys._getframe(1)\n": "sys._getframe",
    "import types\ndef f(c):\n    return types.FunctionType(c, {})\n": "types.FunctionType",
    "import types\ndef f(*a):\n    return types.CodeType(*a)\n": "types.CodeType",
    "from types import LambdaType\n": "types.LambdaType",
    "import typing\ndef f(x):\n    return typing.get_type_hints(x)\n": "typing.get_type_hints",
    "import inspect\ndef f(x):\n    return inspect.get_annotations(x, eval_str=True)\n": "inspect.get_annotations",
    "import logging.config\n": "logging.config",
}
LOADER_BUILTIN_CASES = ("__import__", "breakpoint", "compile", "eval", "exec", "globals", "help", "vars")
INTROSPECTION_CASES = (
    "__builtins__", "__closure__", "__code__", "__dict__", "__globals__", "__import__", "__loader__", "__spec__",
    "__subclasses__", "cr_frame", "f_back", "f_builtins", "f_globals", "f_locals", "gi_frame", "tb_frame",
)


@pytest.mark.parametrize("module", LOADER_MODULE_CASES)
def test_self_loader_capable_modules_are_edges(module):
    assert targets_of(f"import {module}\n") == {module}
    assert targets_of("import json\n") == set()


@pytest.mark.parametrize("source", LOADER_NAME_CASES)
def test_self_loader_capable_names_are_edges(source):
    assert LOADER_NAME_CASES[source] in targets_of(source)


@pytest.mark.parametrize("name", LOADER_BUILTIN_CASES)
def test_self_loader_capable_builtins_are_edges(name):
    found = targets_of(f"def f(x):\n    return {name}(x)\n")
    assert f"builtins.{name}" in found
    assert found - {f"builtins.{name}", "<dynamic> builtins.__import__(x)"} == set()
    assert targets_of(f"def {name}(x):\n    return x\ndef f(x):\n    return {name}(x)\n") == set()


def test_self_the_builtins_namespace_is_an_edge():
    assert targets_of("def f():\n    return __builtins__\n") == {"builtins.__builtins__"}


@pytest.mark.parametrize("attribute", INTROSPECTION_CASES)
def test_self_introspection_attributes_are_edges(attribute):
    assert targets_of(f"def f(x):\n    return x.{attribute}\n") == {f"attribute {attribute}"}
    assert targets_of("def f(x):\n    return x.name\n") == set()


def test_self_module_objects_used_as_values_are_edges():
    assert targets_of("import json\ndef f(x):\n    return json.dumps(x)\n") == set()
    assert targets_of("import json\ndef f(x):\n    return json is None or not json or x\n") == set()
    assert targets_of("import json\ndef f():\n    j = json\n    return j\n") == {"json used as a value"}
    assert targets_of("import importlib\nil = importlib\n") == {"importlib", "importlib used as a value"}
    lookup = "import importlib\ndef f():\n    return getattr(importlib, 'import_module')('_engine')\n"
    assert "importlib used as a value" in targets_of(lookup)
    assert targets_of("import json\ndef f():\n    return vars(json)\n") == {"builtins.vars", "json used as a value"}
    relay = {"_core_b": "from _engine import X\n"}
    assert targets_of("import _core_b\ndef f():\n    return getattr(_core_b, 'X')\n", **relay) == {"_core_b used as a value"}
    assert targets_of("import _core_b\nsb = _core_b\n", **relay) == {"_core_b used as a value"}
    assert targets_of("import _core_b\ndef f():\n    return _core_b.__dict__['X']\n", **relay) == {"attribute __dict__"}


def test_self_aliases_are_kept_for_every_binding_of_a_name():
    first = "def f():\n    import importlib as m\n    return m.import_module('_engine')\n"
    second = "def g():\n    import json as m\n    return m.dumps(1)\n"
    for source in (first + second, second + first):
        assert "_engine" in targets_of(source), source


def test_self_yaml_allows_only_safe_loading():
    safe = (
        "import yaml\nfrom yaml import CSafeLoader as L\n"
        "def f(s):\n    return yaml.safe_load(s), yaml.load(s, Loader=yaml.SafeLoader), yaml.compose(s, L), yaml.YAMLError\n"
        "def g(s):\n    return yaml.load_all(s, L), yaml.compose_all(s, L), yaml.parse(s, L), yaml.scan(s, Loader=L)\n"
    )
    assert targets_of(safe) == set()
    subclass = {"_core_b": "import yaml\nclass Safe(yaml.SafeLoader):\n    pass\n"}
    assert targets_of("import yaml\nfrom _core_b import Safe\ndef f(s):\n    return yaml.load(s, Loader=Safe)\n", **subclass) == set()
    cases = {
        "import yaml\ndef f(s):\n    return yaml.unsafe_load(s)\n": {"yaml.unsafe_load"},
        "import yaml\ndef f(s):\n    return yaml.full_load(s)\n": {"yaml.full_load"},
        "import yaml\ndef f(s):\n    return yaml.load(s)\n": {"yaml.load without a safe loader"},
        "import yaml\ndef f(s):\n    return yaml.load(s, Loader=yaml.Loader)\n": {"yaml.load without a safe loader", "yaml.Loader"},
        "from yaml import Loader\n": {"yaml.Loader"},
        "from yaml import load\ndef f(s):\n    return load(s)\n": {"yaml.load without a safe loader"},
        "from yaml import load\ndef f():\n    return load\n": {"yaml.load"},
        "import yaml\ndef f(c):\n    yaml.add_constructor('!x', c)\n": {"yaml.add_constructor"},
        "import yaml\nfrom _engine import X\ndef f(s):\n    return yaml.load(s, Loader=X)\n": {
            "yaml.load without a safe loader",
            "_engine.X",
        },
    }
    for source, expected in cases.items():
        assert targets_of(source) == expected, source
    unsafe = {"_core_b": "import yaml\nclass Open(yaml.Loader):\n    pass\n"}
    found = edges_of({"_core_a": "import yaml\nfrom _core_b import Open\ndef f(s):\n    return yaml.load(s, Loader=Open)\n", **unsafe})
    assert ("_core_a", "yaml.load without a safe loader") in found and ("_core_b", "yaml.Loader") in found


def test_self_third_party_allow_list():
    assert targets_of("import yaml\nimport tzdata\nfrom zoneinfo import ZoneInfo\n") == set()
    assert targets_of("import requests\n") == {"requests"}
    assert targets_of("from evidence_wiki import host_context\n") == {"evidence_wiki.host_context"}
    engine = "from llm_wiki_engine import context_packet\n"
    assert targets_of(engine) == {"llm_wiki_engine.context_packet"}
    assert targets_of(engine, stem="_core_packets") == set()


def test_self_sibling_shadowing_a_standard_module_is_a_sibling():
    assert targets_of("import json\n", json="X = 1\n") == {"json"}


def test_self_relative_and_missing_imports_are_edges():
    assert targets_of("from . import _core_b\n", _core_b="") == {"._core_b"}
    assert targets_of("import _core_gone\n") == {"_core_gone"}


def test_self_stems_outside_the_membership_are_engine_side_and_core_prefixed_stems_are_checked():
    assert targets_of("import _core_b\n", _core_b="") == set()
    assert targets_of("import _brand_new\n", _brand_new="") == {"_brand_new"}
    assert targets_of("import _engine\n", stem="_core_fresh") == {"_engine"}


RELAY = "from _engine import X\nfrom _engine import X as Y\nZ = Y\n"


def test_self_reexport_through_a_core_stem_is_an_edge():
    assert edges_of({"_core_b": RELAY}) == {("_core_b", "_engine.X")}
    assert targets_of("from _core_b import X\n", _core_b="X = 1\n") == set()
    for name in ("X", "Y", "Z"):
        assert targets_of(f"from _core_b import {name}\n", _core_b=RELAY) == {"_engine.X via _core_b"}, name
    assert targets_of("import _core_b\ndef f():\n    return _core_b.Z\n", _core_b=RELAY) == {"_engine.X via _core_b"}
    assert targets_of("from _core_b import *\n", _core_b=RELAY) == {"_engine.X via _core_b"}
    hops = {"_core_b": RELAY, "_core_c": "from _core_b import Z\n"}
    assert targets_of("from _core_c import Z\n", **hops) == {"_engine.X via _core_c"}
    loaded = {"_core_b": LOADER_IMPORT + "ENGINE = load_workspace_module(Path('.'), '_engine')\n"}
    assert targets_of("from _core_b import ENGINE\n", **loaded) == {"_engine via _core_b"}
    packet = {"_core_packets": "from llm_wiki_engine import api\n"}
    assert targets_of("from _core_packets import api\n", **packet) == {"llm_wiki_engine.api via _core_packets"}


MIXED = (
    "from _engine import X\n"
    "import _native\n"
    "def helper():\n    return 2\n"
    "def effect():\n    return _native.read()\n"
    "def pure():\n    return helper()\n"
)
MIXED_SPLIT = {"_mixed": {"core": ("pure",), "engine": ("effect",), "packet": ()}}


def mixed_edges(source: str, split=None) -> set[Edge]:
    return edges_of({"_mixed": source, "_native": ""}, synthetic(split=split or MIXED_SPLIT))


def test_self_split_stem_counts_only_core_code():
    assert mixed_edges(MIXED) == set()
    assert mixed_edges(MIXED.replace("return 2", "return X")) == {("_mixed", "_engine.X")}
    local = MIXED.replace("return helper()", "import _native as n\n    return n.read()")
    assert mixed_edges(local) == {("_mixed", "_native"), ("_mixed", "_native.read")}


def test_self_engine_side_of_a_split_stem_is_free():
    engine_import = MIXED.replace("return _native.read()", "import _other\n    return _other")
    assert mixed_edges(engine_import) == set()
    assert mixed_edges(MIXED + "def tool():\n    import importlib\n    return importlib\n") == set()


def test_self_core_name_reaching_an_engine_name_is_an_edge():
    calls_engine = MIXED + "def pure2():\n    return effect()\n"
    assert mixed_edges(calls_engine) == set()
    widened = {"_mixed": {"core": ("pure", "pure2"), "engine": ("effect",), "packet": ()}}
    assert mixed_edges(calls_engine, widened) == {("_mixed", "_mixed.effect")}


def test_self_moving_a_name_to_the_engine_side_changes_its_edges():
    uses_import = MIXED.replace("return 2", "return X")
    demoted = {"_mixed": {"core": ("pure",), "engine": ("effect", "helper"), "packet": ()}}
    assert mixed_edges(uses_import) == {("_mixed", "_engine.X")}
    assert mixed_edges(uses_import, demoted) == {("_mixed", "_mixed.helper")}


def test_self_importing_any_name_of_a_split_stem_is_an_edge():
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    sources = {"_mixed": "def pure():\n    return 1\n", "_core_a": "from _mixed import pure\n"}
    assert edges_of(sources, membership) == {("_core_a", "_mixed.pure")}


def test_self_a_star_import_in_a_split_stem_counts_against_the_core():
    membership = synthetic(split={"_mixed": {"core": ("pure",), "engine": (), "packet": ()}})
    assert edges_of({"_mixed": "def pure():\n    return 1\n"}, membership) == set()
    assert edges_of({"_mixed": "from _engine import *\ndef pure():\n    return 1\n"}, membership) == {("_mixed", "_engine.*")}


PACKETS = (
    "from llm_wiki_engine import api\n"
    "MANIFEST = 'm'\n"
    "def helper():\n    return api\n"
    "def validate(document):\n    return helper(), MANIFEST\n"
    "def other(document):\n    return MANIFEST\n"
    "class IntakeInvalid(ValueError):\n    pass\n"
)
PACKETS_SPLIT = {"_packets": {"core": ("IntakeInvalid", "other", "validate"), "engine": (), "packet": ("validate",)}}


def test_self_packet_permission_covers_only_what_packet_names_alone_reach():
    def edges(source: str) -> set[Edge]:
        return edges_of({"_packets": source}, synthetic(split=PACKETS_SPLIT))

    assert edges(PACKETS) == set()
    shared_helper = PACKETS.replace("return MANIFEST\nclass", "return helper()\nclass")
    assert edges(shared_helper) == {("_packets", "llm_wiki_engine.api")}
    shared_constant = PACKETS.replace("MANIFEST = 'm'", "MANIFEST = api.NAME")
    assert edges(shared_constant) == {("_packets", "llm_wiki_engine.api")}
    error_class = PACKETS.replace("class IntakeInvalid(ValueError):\n    pass", "class IntakeInvalid(ValueError):\n    kind = api")
    assert edges(error_class) == {("_packets", "llm_wiki_engine.api")}


def test_self_removing_a_core_stem_from_the_membership_shows_up():
    sources = {"_core_a": "from _core_b import X\n", "_core_b": "X = 1\n"}
    assert edges_of(sources, membership_from(["_core_a", "_core_b"], {}, prefix="_never_")) == set()
    assert edges_of(sources, membership_from(["_core_a"], {}, prefix="_never_")) == {("_core_a", "_core_b.X")}


def test_self_membership_pin_moves_with_every_demotion():
    pin = membership_pin(WHOLE_CORE_STEMS, SPLIT_STEMS)
    assert membership_pin(WHOLE_CORE_STEMS[1:], SPLIT_STEMS) != pin
    stem = next(iter(SPLIT_STEMS))
    fewer = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "core": SPLIT_STEMS[stem]["core"][1:]}}
    assert membership_pin(WHOLE_CORE_STEMS, fewer) != pin
    wider = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "packet": SPLIT_STEMS[stem]["core"]}}
    assert membership_pin(WHOLE_CORE_STEMS, wider) != pin
    assert membership_pin(WHOLE_CORE_STEMS, {k: v for k, v in SPLIT_STEMS.items() if k != stem}) != pin
    engine_only = {**SPLIT_STEMS, stem: {**SPLIT_STEMS[stem], "engine": ()}}
    assert membership_pin(WHOLE_CORE_STEMS, engine_only) == pin


def test_self_membership_gaps_name_what_the_tree_lost():
    sources = {"_core_a": "", "_mixed": "def pure():\n    return 1\n"}
    analysis = TreeAnalysis(sources, sources.__getitem__, synthetic())
    split = {"_mixed": {"core": ("pure",), "engine": (), "packet": ()}}
    assert membership_gaps(analysis, ["_core_a"], split) == []
    assert membership_gaps(analysis, ["_core_a", "_gone"], split) == ["_gone"]
    assert membership_gaps(analysis, ["_core_a"], {"_mixed": {"core": ("pure", "moved")}}) == ["_mixed.moved"]
    assert membership_gaps(analysis, [], {"_absent": {"core": ("x",)}}) == ["_absent"]


def test_self_ratchet_reports_new_and_stale_edges():
    old = {("_a", "_x"): {"f"}}
    assert ratchet_failures(old, old, "t") == []
    added = ratchet_failures({**old, ("_a", "_y"): {"g", "h"}}, old, "t")
    assert len(added) == 1 and "new edge" in added[0] and "_a -> _y (in g, h)" in added[0]
    stale = ratchet_failures({}, old, "t")
    assert len(stale) == 1 and "Delete this entry" in stale[0]


def test_self_trees_must_agree(tmp_path):
    assert tree_differences({("_a", "_x")}, {("_a", "_x")}) == []
    assert tree_differences({("_a", "_x")}, set()) == [f"only in {TREES[0]}: ['_a', '_x']"]
    first, second = tmp_path / "one", tmp_path / "two"
    for directory, body in ((first, "import json\n"), (second, "import _engine\n")):
        directory.mkdir()
        (directory / "_engine.py").write_text("X = 1\n", encoding="utf-8")
        (directory / "_core_a.py").write_text(body, encoding="utf-8")
    one, two = directory_analysis(first, synthetic()).edges(), directory_analysis(second, synthetic()).edges()
    assert tree_differences(one, two, ("1", "2")) == ["only in 2: ['_core_a', '_engine']"]


def test_self_baseline_layout_is_strict():
    entries = (("_a", "_x"), ("_b", "_y"))
    text = render_baseline(entries)
    assert parse_baseline(text) == entries
    broken = [
        text.replace('"edges"', '"extra": 1,\n  "edges"'),
        text + "\n",
        render_baseline(tuple(reversed(entries))),
        render_baseline(entries + entries[-1:]),
        text.replace(BASIS_COMMIT, "0" * 40),
        text.replace(f'"version": {BASELINE_FORMAT_VERSION}', '"version": 1'),
        text.replace('"basis"', '"format": "x",\n  "basis"'),
        text.replace('"_x"]', '""]'),
        text.replace('"_x"]', '"_x", "_z"]'),
    ]
    for candidate in broken:
        with pytest.raises(BaselineInvalid):
            parse_baseline(candidate)
    with pytest.raises(BaselineInvalid):
        parse_baseline(text, version=1)
    with pytest.raises(BaselineInvalid):
        parse_baseline(text, basis="0" * 40)


def test_self_frozen_reference_refuses_added_entries():
    kept = ("_a", "_x")
    digests = frozenset({entry_digest(kept)})
    assert frozen_reference_failures([kept], 1, digests) == []
    assert frozen_reference_failures([], 1, digests) == []
    swapped = frozen_reference_failures([("_a", "_y")], 1, digests)
    assert len(swapped) == 1 and "cannot be added" in swapped[0]
    assert "ceiling" in frozen_reference_failures([kept, kept], 1, digests)[0]


# -- the comparison with the default branch's copy ------------------------------------

SYNTHETIC_POLICY = {
    "ALLOWED_THIRD_PARTY": "subset",
    "BASELINE_CEILING": "ceiling",
    "BASELINE_FORMAT_VERSION": "same",
    "BASIS_COMMIT": "same",
    "CONSTANT_POLICY": "free",
    "CORE_PREFIX": "same",
    "DEFAULT_REF": "same",
    "LOADER_MODULES": "superset",
    "MODULE_RELATIVE": "same",
    "SPLIT_STEMS": "split",
    "TREES": "same",
    "WHOLE_CORE_STEMS": "whole",
}


def synthetic_guard(basis: str, **overrides: Any) -> str:
    constants: dict[str, Any] = {
        "CONSTANT_POLICY": SYNTHETIC_POLICY,
        "ALLOWED_THIRD_PARTY": ("tzdata", "yaml"),
        "BASELINE_CEILING": 1,
        "BASELINE_FORMAT_VERSION": BASELINE_FORMAT_VERSION,
        "BASIS_COMMIT": basis,
        "CORE_PREFIX": CORE_PREFIX,
        "DEFAULT_REF": DEFAULT_REF,
        "LOADER_MODULES": ("importlib", "pickle"),
        "MODULE_RELATIVE": MODULE_RELATIVE,
        "SPLIT_STEMS": {"_mixed": {"core": ("pure",), "engine": (), "packet": ("pure",)}},
        "TREES": TREES,
        "WHOLE_CORE_STEMS": ("_pure",),
    }
    constants.update(overrides)
    body = "".join(f"{name} = {value!r}\n" for name, value in constants.items() if value is not None)
    return body + "\n\ndef analyse():\n    return 1\n"


def everything_defined(stem: str, name: str | None) -> bool:
    return True


def loosened(old_overrides=None, new_overrides=None, old_entries=(("_pure", "_engine.X"),), new_entries=None):
    old = synthetic_guard("a" * 40, **(old_overrides or {}))
    new = synthetic_guard("a" * 40, **(new_overrides or {}))
    old_basis = Definitions.read(old).value("BASIS_COMMIT")
    new_basis = Definitions.read(new).value("BASIS_COMMIT")
    old_text = render_baseline(old_entries, old_basis)
    new_text = render_baseline(old_entries if new_entries is None else new_entries, new_basis)
    return loosening_report(old, new, old_text, new_text, everything_defined)


def test_self_every_module_constant_must_be_classified():
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40))) == []
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, SNEAKY=1))) == [
        "module constant SNEAKY is not classified in CONSTANT_POLICY"
    ]
    stale = {**SYNTHETIC_POLICY, "GONE": "same"}
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, CONSTANT_POLICY=stale))) == [
        "CONSTANT_POLICY classifies GONE, which is not defined"
    ]
    odd = {**SYNTHETIC_POLICY, "TREES": "loose"}
    assert classification_failures(Definitions.read(synthetic_guard("a" * 40, CONSTANT_POLICY=odd))) == [
        "CONSTANT_POLICY gives TREES the unknown kind 'loose'"
    ]


def test_self_loosening_since_the_default_branch_fails():
    assert loosened() == ([], [])
    assert loosened(new_entries=()) == ([], [])
    cases = {
        "ceiling": {"BASELINE_CEILING": 2},
        "allow-list": {"ALLOWED_THIRD_PARTY": ("requests", "tzdata", "yaml")},
        "loader list": {"LOADER_MODULES": ("importlib",)},
        "reference": {"DEFAULT_REF": "HEAD"},
        "path": {"MODULE_RELATIVE": "tests/elsewhere.py"},
        "prefix": {"CORE_PREFIX": "_"},
        "whole stem": {"WHOLE_CORE_STEMS": ()},
        "core name": {"SPLIT_STEMS": {"_mixed": {"core": (), "engine": (), "packet": ()}}},
        "split stem": {"SPLIT_STEMS": {}},
        "packet name": {"SPLIT_STEMS": {"_mixed": {"core": ("pure", "x"), "engine": (), "packet": ("pure", "x")}}},
        "unclassified": {"SNEAKY": 1},
        "kind changed": {"CONSTANT_POLICY": {**SYNTHETIC_POLICY, "BASELINE_CEILING": "free"}},
        "renamed": {"BASELINE_CEILING": None, "CEILING": 9, "CONSTANT_POLICY": {
            **{k: v for k, v in SYNTHETIC_POLICY.items() if k != "BASELINE_CEILING"}, "CEILING": "free"}},
    }
    for case, overrides in cases.items():
        failures, _ = loosened(new_overrides=overrides)
        assert failures, case
    failures, _ = loosened(new_entries=(("_pure", "_engine.X"), ("_pure", "_engine.Y")))
    assert any("gained entries" in failure for failure in failures)


def test_self_a_moved_basis_and_an_old_baseline_format_are_reported_not_raised():
    failures, _ = loosened(new_overrides={"BASIS_COMMIT": "b" * 40})
    assert any(failure.startswith("BASIS_COMMIT changed") for failure in failures)
    old = synthetic_guard("a" * 40, BASELINE_FORMAT_VERSION=1)
    old_text = '{"format": "x", "version": 1, "edges": [["_pure", "core:<module>", "_engine.X"]]}\n'
    new = synthetic_guard("a" * 40)
    failures, _ = loosening_report(old, new, old_text, render_baseline((), "a" * 40), everything_defined)
    assert any("default branch's baseline cannot be read" in failure for failure in failures)
    assert any(failure.startswith("BASELINE_FORMAT_VERSION changed") for failure in failures)


def test_self_changed_analyser_code_is_listed_for_review():
    old = synthetic_guard("a" * 40)
    new = old.replace("return 1", "return 2")
    text = render_baseline((), "a" * 40)
    failures, notes = loosening_report(old, new, text, text, everything_defined)
    assert failures == [] and notes == ["analyser changed since the default branch, needs review: analyse (changed)"]


def test_self_demotion_is_allowed_once_the_code_is_gone():
    def gone(stem: str, name: str | None) -> bool:
        return stem != "_pure" and name != "pure"

    old = synthetic_guard("a" * 40)
    text = render_baseline((), "a" * 40)
    demoted = synthetic_guard("a" * 40, WHOLE_CORE_STEMS=(), SPLIT_STEMS={"_mixed": {"core": (), "engine": (), "packet": ()}})
    assert loosening_report(old, demoted, text, text, gone)[0] == []
    assert loosening_report(old, demoted, text, text, everything_defined)[0]


# -- the history checks, against a real throwaway repository ----------------------------


def commit_everything(tmp_path: Path, message: str) -> str:
    """Commit the whole working tree of the repository at ``tmp_path``; return the commit."""

    _git_in(tmp_path, "add", "-A")
    identity = ("-c", "user.name=guard", "-c", "user.email=guard@example.invalid", "-c", "commit.gpgsign=false")
    assert _git_in(tmp_path, *identity, "commit", "-q", "-m", message) is not None
    return _git_in(tmp_path, "rev-parse", "HEAD").decode("ascii").strip()


def build_history_repo(tmp_path: Path) -> tuple[Path, str]:
    """A basis commit with one edge, then the guard on a remote-tracking ``origin/main``."""

    if _git_in(tmp_path, "--version") is None:
        pytest.skip("git is not available")
    repo = tmp_path / "repo"
    scripts = repo / TREES[0]
    scripts.mkdir(parents=True)
    (scripts / "_engine.py").write_text("X = 1\nY = 2\n", encoding="utf-8")
    (scripts / "_pure.py").write_text("from _engine import X\n", encoding="utf-8")
    (scripts / "_mixed.py").write_text("def pure():\n    return 1\n", encoding="utf-8")
    assert _git_in(repo, "init", "-q") is not None
    basis = commit_everything(repo, "basis")
    guard, baseline = repo / MODULE_RELATIVE, repo / BASELINE_RELATIVE
    guard.parent.mkdir(parents=True)
    baseline.parent.mkdir(parents=True)
    guard.write_text(synthetic_guard(basis), encoding="utf-8")
    baseline.write_text(render_baseline([("_pure", "_engine.X")], basis), encoding="utf-8")
    commit_everything(repo, "guard")
    assert _git_in(repo, "update-ref", "refs/remotes/origin/main", "HEAD") is not None
    return repo, basis


@pytest.fixture(scope="module")
def history_template(tmp_path_factory) -> tuple[Path, str]:
    return build_history_repo(tmp_path_factory.mktemp("history"))


def history_repo(tmp_path: Path, template: tuple[Path, str]) -> tuple[Path, str]:
    """A private copy of the module's throwaway repository, so a test may commit and move refs."""

    repo = tmp_path / "repo"
    shutil.copytree(template[0], repo, symlinks=True)
    return repo, template[1]


def history(repo: Path, source: str, baseline_text: str, ref: str = "origin/main") -> tuple[list[str], list[str]]:
    return basis_failures(repo, source, baseline_text), default_branch_report(repo, ref, source, baseline_text)[0]


def test_self_history_passes_an_unchanged_branch(tmp_path, history_template, capsys):
    repo, basis = history_repo(tmp_path, history_template)
    source = synthetic_guard(basis)
    assert history(repo, source, render_baseline([("_pure", "_engine.X")], basis)) == ([], [])
    assert main(["--verify-against", "origin/main"], repo=repo) == 0
    assert "0 failure(s)" in capsys.readouterr().out


def test_self_history_refuses_an_added_edge(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    (repo / TREES[0] / "_pure.py").write_text("from _engine import X, Y\n", encoding="utf-8")
    commit_everything(repo, "later")
    entries = [("_pure", "_engine.X"), ("_pure", "_engine.Y")]
    at_basis, since = history(repo, synthetic_guard(basis), render_baseline(entries, basis))
    assert at_basis == [f"['_pure', '_engine.Y'] is not an edge of the basis tree {basis[:12]}"]
    assert any("gained entries" in failure for failure in since)


def test_self_history_reports_a_moved_basis(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    (repo / TREES[0] / "_pure.py").write_text("from _engine import X, Y\n", encoding="utf-8")
    later = commit_everything(repo, "later")
    entries = [("_pure", "_engine.X"), ("_pure", "_engine.Y")]
    at_basis, since = history(repo, synthetic_guard(later), render_baseline(entries, later))
    assert at_basis == []  # the basis check alone is defeated by moving the basis
    assert any(failure.startswith("BASIS_COMMIT changed") for failure in since)


def test_self_history_refuses_a_loosened_constant_and_a_demoted_stem(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    baseline_text = render_baseline([("_pure", "_engine.X")], basis)
    for overrides in ({"BASELINE_CEILING": 5}, {"WHOLE_CORE_STEMS": ()}, {"SNEAKY": 1}):
        assert default_branch_report(repo, "origin/main", synthetic_guard(basis, **overrides), baseline_text)[0], overrides


def test_self_history_refuses_to_compare_with_the_branch_itself(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    source, baseline_text = synthetic_guard(basis), render_baseline([("_pure", "_engine.X")], basis)
    for ref in ("HEAD", basis):
        failures, _ = default_branch_report(repo, ref, source, baseline_text)
        assert failures and "not a remote-tracking reference" in failures[0], ref


def test_self_manual_command_fails_when_history_is_missing(tmp_path, history_template, capsys):
    repo, basis = history_repo(tmp_path, history_template)
    plain = tmp_path / "plain"
    for relative in (MODULE_RELATIVE, BASELINE_RELATIVE):
        (plain / relative).parent.mkdir(parents=True, exist_ok=True)
        (plain / relative).write_text((repo / relative).read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["--verify-against", "origin/main"], repo=plain) == 1
    assert "not inside a git checkout" in capsys.readouterr().err
    assert _git_in(repo, "update-ref", "refs/remotes/origin/main", basis) is not None
    assert main(["--verify-against", "origin/main"], repo=repo) == 1
    assert "has no tests/test_core_layering.py" in capsys.readouterr().err
    assert main(["--verify-against", "origin/absent"], repo=repo) == 1


def test_self_history_runs_only_at_the_top_of_its_own_checkout(tmp_path, history_template):
    repo, basis = history_repo(tmp_path, history_template)
    with pytest.raises(HistoryUnavailable, match="not"):
        basis_failures(repo / TREES[0], synthetic_guard(basis), render_baseline([("_pure", "_engine.X")], basis))
    with pytest.raises(HistoryUnavailable):
        basis_failures(tmp_path, synthetic_guard(basis), "")


# -- nothing writes the baseline ------------------------------------------------------


def test_self_writer_scan_sees_writes():
    flagged = (
        "BASELINE_PATH.write_text('x')",
        "BASELINE_PATH.open('w')",
        "BASELINE_PATH.open(mode='a')",
        "open(BASELINE_PATH, 'w')",
        "os.replace(tmp, BASELINE_PATH)",
        "shutil.copy(a, BASELINE_PATH)",
        "json.dump(d, f)",
        "subprocess.run(['cp', a, b])",
        "if False:\n    BASELINE_PATH.write_text('x')",
        "def t(tmp_path):\n    BASELINE_PATH.write_text('x')",
        "def t(tmp_path):\n    _git_in(REPO_ROOT, 'checkout', 'x')",
        "def t(other):\n    (other / 'a').write_text('x')",
        "_git_in(REPO_ROOT, 'commit')",
    )
    for source in flagged:
        assert writer_findings(ast.parse(source)), source
    clean = (
        "BASELINE_PATH.read_text()",
        "BASELINE_PATH.open()",
        "open(BASELINE_PATH, 'rb')",
        "'ab'.replace('a', 'b')",
        "os.environ.get('x')",
        "_git_in(REPO_ROOT, 'cat-file', '-e', 'x')",
        "def t(tmp_path):\n    d = tmp_path / 'x'\n    d.mkdir()\n    (d / 'a').write_text('x')",
        "def t(tmp_path):\n    repo, _ = make(tmp_path)\n    _git_in(repo, 'commit')",
        "def t(tmp_path):\n    for d, b in ((tmp_path / 'a', 1),):\n        d.write_text(b)",
    )
    for source in clean:
        assert writer_findings(ast.parse(source)) == [], source


def test_self_analyser_reads_scripts_without_importing_them():
    before = set(sys.modules)
    assert directory_analysis(REPO_ROOT / SOURCE_TREE, MEMBERSHIP).edges()
    stems = {path.stem for path in (REPO_ROOT / SOURCE_TREE).glob("*.py")}
    assert not (set(sys.modules) - before) & stems


if __name__ == "__main__":
    raise SystemExit(main())
